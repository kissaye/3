"""
SQLite storage helpers for product-prototype mode.
This keeps data in a local DB for more realistic behavior.
"""
from __future__ import annotations

import os
import sqlite3
from typing import Dict, List

import pandas as pd
from utils import read_csv_robust


TABLES = {
    "projects": [
        ("project_id", "TEXT PRIMARY KEY"),
        ("project_name", "TEXT"),
        ("project_type", "TEXT"),
        ("dept_id", "TEXT"),
        ("leader_id", "TEXT"),
        ("start_date", "TEXT"),
        ("end_date", "TEXT"),
        ("risk_level", "TEXT"),
        ("risk_score", "REAL"),
        ("risk_reason", "TEXT"),
        ("ai_summary", "TEXT"),
        ("status", "TEXT"),
        ("note", "TEXT"),
    ],
    "budget_total": [
        ("budget_id", "TEXT PRIMARY KEY"),
        ("project_id", "TEXT"),
        ("base_budget_total", "REAL"),
        ("adjustment_ratio", "REAL"),
        ("adjust_budget", "REAL"),
        ("approved_budget_total", "REAL"),
        ("approval_date", "TEXT"),
        ("adjust_reason", "TEXT"),
        ("adjust_date", "TEXT"),
    ],
    "budget_item": [
        ("budget_item_id", "TEXT PRIMARY KEY"),
        ("budget_id", "TEXT"),
        ("cost_category", "TEXT"),
        ("base_amount", "REAL"),
        ("approved_amount", "REAL"),
        ("calc_formula", "TEXT"),
        ("data_source", "TEXT"),
    ],
    "expense_detail": [
        ("expense_id", "TEXT PRIMARY KEY"),
        ("project_id", "TEXT"),
        ("cost_category", "TEXT"),
        ("amount", "REAL"),
        ("expense_date", "TEXT"),
        ("payee", "TEXT"),
        ("pay_method", "TEXT"),
        ("budget_item_id", "TEXT"),
        ("status", "TEXT"),
        ("change_doc_id", "TEXT"),
    ],
    "voucher": [
        ("voucher_id", "TEXT PRIMARY KEY"),
        ("expense_id", "TEXT"),
        ("voucher_type", "TEXT"),
        ("file_hash", "TEXT"),
        ("file_path", "TEXT"),
        ("issue_date", "TEXT"),
        ("amount", "REAL"),
        ("ai_raw", "TEXT"),
        ("ai_items", "TEXT"),
        ("ai_total", "TEXT"),
        ("ai_reasonable", "TEXT"),
        ("ai_reason", "TEXT"),
    ],
    "multimodal_evidence": [
        ("evidence_id", "TEXT PRIMARY KEY"),
        ("expense_id", "TEXT"),
        ("evidence_type", "TEXT"),
        ("feature_hash", "TEXT"),
        ("extracted_info", "TEXT"),
        ("confidence", "REAL"),
        ("ai_summary", "TEXT"),
    ],
    "audit_hash": [
        ("proof_id", "TEXT PRIMARY KEY"),
        ("expense_id", "TEXT"),
        ("voucher_hash", "TEXT"),
        ("multimodal_hash", "TEXT"),
        ("chain_time", "TEXT"),
        ("chain_tx_id", "TEXT"),
    ],
    "audit_chain_event": [
        ("event_id", "TEXT PRIMARY KEY"),
        ("expense_id", "TEXT"),
        ("project_id", "TEXT"),
        ("source", "TEXT"),
        ("payload_json", "TEXT"),
        ("payload_hash", "TEXT"),
        ("voucher_hash", "TEXT"),
        ("multimodal_hash", "TEXT"),
        ("prev_block_hash", "TEXT"),
        ("block_hash", "TEXT"),
        ("block_height", "INTEGER"),
        ("chain_time", "TEXT"),
        ("chain_tx_id", "TEXT"),
        ("actor_role", "TEXT"),
        ("created_at", "TEXT"),
    ],
    "execution_rate": [
        ("stat_id", "TEXT PRIMARY KEY"),
        ("project_id", "TEXT"),
        ("cost_category", "TEXT"),
        ("period_type", "TEXT"),
        ("period_start", "TEXT"),
        ("period_end", "TEXT"),
        ("budget_amount", "REAL"),
        ("valid_expense", "REAL"),
        ("execution_rate", "REAL"),
        ("status", "TEXT"),
        ("anomaly_reason", "TEXT"),
    ],
    "audit_case": [
        ("case_id", "TEXT PRIMARY KEY"),
        ("project_id", "TEXT"),
        ("expense_id", "TEXT"),
        ("status", "TEXT"),
        ("stage", "TEXT"),
        ("created_at", "TEXT"),
        ("updated_at", "TEXT"),
        ("summary", "TEXT"),
        ("owner_role", "TEXT"),
        ("assignee_role", "TEXT"),
        ("assignee_id", "TEXT"),
        ("sla_due", "TEXT"),
        ("priority", "TEXT"),
        ("last_action", "TEXT"),
    ],
    "audit_log": [
        ("log_id", "TEXT PRIMARY KEY"),
        ("case_id", "TEXT"),
        ("action", "TEXT"),
        ("note", "TEXT"),
        ("actor_role", "TEXT"),
        ("created_at", "TEXT"),
    ],
    "etl_state": [
        ("source_name", "TEXT PRIMARY KEY"),
        ("last_sync", "TEXT"),
        ("last_mtime", "REAL"),
        ("last_hash", "TEXT"),
        ("row_count", "INTEGER"),
        ("note", "TEXT"),
    ],
    "finance_snapshot": [
        ("snapshot_id", "TEXT PRIMARY KEY"),
        ("project_id", "TEXT"),
        ("period_start", "TEXT"),
        ("period_end", "TEXT"),
        ("budget_total", "REAL"),
        ("expense_total", "REAL"),
        ("execution_rate", "REAL"),
        ("risk_state", "TEXT"),
        ("notes", "TEXT"),
    ],
    "ai_analysis": [
        ("analysis_id", "TEXT PRIMARY KEY"),
        ("project_id", "TEXT"),
        ("forecast_budget", "REAL"),
        ("anomaly_score", "REAL"),
        ("performance_score", "REAL"),
        ("suggestion", "TEXT"),
        ("ai_summary", "TEXT"),
        ("kpi_breakdown", "TEXT"),
        ("anomaly_detail", "TEXT"),
        ("created_at", "TEXT"),
    ],
    "resource_optimization": [
        ("opt_id", "TEXT PRIMARY KEY"),
        ("project_id", "TEXT"),
        ("current_budget", "REAL"),
        ("suggested_budget", "REAL"),
        ("delta_budget", "REAL"),
        ("action", "TEXT"),
        ("reason", "TEXT"),
        ("created_at", "TEXT"),
    ],
    "action_log": [
        ("log_id", "TEXT PRIMARY KEY"),
        ("actor_role", "TEXT"),
        ("action", "TEXT"),
        ("project_id", "TEXT"),
        ("target_type", "TEXT"),
        ("target_id", "TEXT"),
        ("note", "TEXT"),
        ("before_snapshot", "TEXT"),
        ("after_snapshot", "TEXT"),
        ("created_at", "TEXT"),
    ],
    "budget_adjustment_history": [
        ("adjust_id", "TEXT PRIMARY KEY"),
        ("project_id", "TEXT"),
        ("budget_id", "TEXT"),
        ("prev_approved_budget", "REAL"),
        ("delta_budget", "REAL"),
        ("new_approved_budget", "REAL"),
        ("adjustment_ratio", "REAL"),
        ("adjust_reason", "TEXT"),
        ("approval_note", "TEXT"),
        ("approved_by", "TEXT"),
        ("approved_role", "TEXT"),
        ("created_at", "TEXT"),
    ],
    "project_approval_note": [
        ("note_id", "TEXT PRIMARY KEY"),
        ("project_id", "TEXT"),
        ("stage", "TEXT"),
        ("decision", "TEXT"),
        ("note", "TEXT"),
        ("actor_id", "TEXT"),
        ("actor_role", "TEXT"),
        ("created_at", "TEXT"),
    ],
    "process_deadline_event": [
        ("event_id", "TEXT PRIMARY KEY"),
        ("project_id", "TEXT"),
        ("event_type", "TEXT"),
        ("event_time", "TEXT"),
        ("note", "TEXT"),
        ("actor_id", "TEXT"),
        ("actor_role", "TEXT"),
        ("created_at", "TEXT"),
    ],
    "data_governance": [
        ("profile_id", "TEXT PRIMARY KEY"),
        ("table_name", "TEXT"),
        ("source_name", "TEXT"),
        ("row_count", "INTEGER"),
        ("data_hash", "TEXT"),
        ("quality_score", "REAL"),
        ("issues_json", "TEXT"),
        ("profile_json", "TEXT"),
        ("created_at", "TEXT"),
    ],
    "governance_decision": [
        ("decision_id", "TEXT PRIMARY KEY"),
        ("project_id", "TEXT"),
        ("decision", "TEXT"),
        ("score", "REAL"),
        ("precedence", "TEXT"),
        ("conflicts_json", "TEXT"),
        ("evidence_json", "TEXT"),
        ("created_at", "TEXT"),
        ("source", "TEXT"),
    ],
    "rule_library_meta": [
        ("meta_id", "TEXT PRIMARY KEY"),
        ("version", "TEXT"),
        ("is_active", "INTEGER"),
        ("updated_at", "TEXT"),
        ("updated_by", "TEXT"),
        ("note", "TEXT"),
    ],
    "rule_hit_log": [
        ("hit_id", "TEXT PRIMARY KEY"),
        ("rule_id", "TEXT"),
        ("rule_name", "TEXT"),
        ("project_id", "TEXT"),
        ("expense_id", "TEXT"),
        ("question", "TEXT"),
        ("matched_keywords", "TEXT"),
        ("matched_tokens", "TEXT"),
        ("matched_fields", "TEXT"),
        ("explain", "TEXT"),
        ("severity", "TEXT"),
        ("library_version", "TEXT"),
        ("result_summary", "TEXT"),
        ("created_at", "TEXT"),
    ],
    "rule_review_task": [
        ("review_id", "TEXT PRIMARY KEY"),
        ("project_id", "TEXT"),
        ("expense_id", "TEXT"),
        ("question", "TEXT"),
        ("question_masked", "TEXT"),
        ("context", "TEXT"),
        ("ai_result_json", "TEXT"),
        ("final_result_json", "TEXT"),
        ("review_status", "TEXT"),
        ("review_decision", "TEXT"),
        ("review_note", "TEXT"),
        ("created_by", "TEXT"),
        ("created_role", "TEXT"),
        ("reviewer_id", "TEXT"),
        ("reviewer_role", "TEXT"),
        ("model", "TEXT"),
        ("library_version", "TEXT"),
        ("legal_basis", "TEXT"),
        ("pii_masked", "INTEGER"),
        ("created_at", "TEXT"),
        ("reviewed_at", "TEXT"),
    ],
    "sync_job_log": [
        ("job_id", "TEXT PRIMARY KEY"),
        ("adapter_name", "TEXT"),
        ("status", "TEXT"),
        ("attempts", "INTEGER"),
        ("retry_count", "INTEGER"),
        ("started_at", "TEXT"),
        ("finished_at", "TEXT"),
        ("message", "TEXT"),
        ("error", "TEXT"),
        ("stats_json", "TEXT"),
    ],
    "evidence_structured": [
        ("structured_id", "TEXT PRIMARY KEY"),
        ("evidence_id", "TEXT"),
        ("expense_id", "TEXT"),
        ("project_id", "TEXT"),
        ("evidence_type", "TEXT"),
        ("scene_label", "TEXT"),
        ("people_count", "INTEGER"),
        ("transcript", "TEXT"),
        ("keywords_json", "TEXT"),
        ("confidence", "REAL"),
        ("source", "TEXT"),
        ("created_at", "TEXT"),
    ],
}


def connect(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    return sqlite3.connect(db_path)


def init_db(db_path: str) -> None:
    # Create tables if not exist
    conn = connect(db_path)
    cur = conn.cursor()
    for table, cols in TABLES.items():
        col_def = ", ".join([f"{name} {dtype}" for name, dtype in cols])
        cur.execute(f"CREATE TABLE IF NOT EXISTS {table} ({col_def})")
        # Add missing columns for existing tables (lightweight migration)
        cur.execute(f"PRAGMA table_info({table})")
        existing_cols = {row[1] for row in cur.fetchall()}
        for name, dtype in cols:
            if name not in existing_cols:
                cur.execute(f"ALTER TABLE {table} ADD COLUMN {name} {dtype}")
    conn.commit()
    conn.close()


def replace_table(conn: sqlite3.Connection, table: str, df: pd.DataFrame) -> None:
    # Drop and recreate for clean re-import
    cur = conn.cursor()
    cur.execute(f"DELETE FROM {table}")
    if df.empty:
        return
    # Align DataFrame columns to table schema
    table_cols = [name for name, _ in TABLES[table]]
    for col in table_cols:
        if col not in df.columns:
            df[col] = None
    df = df[table_cols]
    pk_col = table_cols[0]
    if pk_col in df.columns:
        # Keep the latest row for duplicated primary keys to avoid insert failure.
        df = df.drop_duplicates(subset=[pk_col], keep="last")
    df.to_sql(table, conn, if_exists="append", index=False)


def upsert_table(conn: sqlite3.Connection, table: str, df: pd.DataFrame, key_cols: List[str] | None = None) -> None:
    # Insert or replace rows by primary key(s)
    if df.empty:
        return
    table_cols = [name for name, _ in TABLES[table]]
    for col in table_cols:
        if col not in df.columns:
            df[col] = None
    df = df[table_cols]

    if not key_cols:
        key_cols = [table_cols[0]]

    placeholders = ",".join(["?"] * len(table_cols))
    cols = ",".join(table_cols)
    sql = f"INSERT OR REPLACE INTO {table} ({cols}) VALUES ({placeholders})"
    conn.executemany(sql, df.values.tolist())


def load_csvs_to_db(db_path: str, data_dir: str) -> None:
    # Load all CSVs into SQLite
    init_db(db_path)
    conn = connect(db_path)

    csv_map = {
        "projects": "projects.csv",
        "budget_total": "budget_total.csv",
        "budget_item": "budget_item.csv",
        "expense_detail": "expense_detail.csv",
        "voucher": "voucher.csv",
        "multimodal_evidence": "multimodal_evidence.csv",
        "audit_hash": "audit_hash.csv",
        "audit_chain_event": "audit_chain_event.csv",
        "execution_rate": "execution_rate.csv",
        "finance_snapshot": "finance_snapshot.csv",
        "ai_analysis": "analysis_report.csv",
        "resource_optimization": "resource_optimization.csv",
    }

    for table, fname in csv_map.items():
        path = os.path.join(data_dir, fname)
        if not os.path.exists(path):
            continue
        df = read_csv_robust(path)
        replace_table(conn, table, df)

    conn.commit()
    conn.close()


def query_df(db_path: str, sql: str, params: List | None = None) -> pd.DataFrame:
    conn = connect(db_path)
    df = pd.read_sql_query(sql, conn, params=params or [])
    conn.close()
    return df


def insert_project(conn: sqlite3.Connection, row: Dict[str, str]) -> None:
    # Insert a new project record
    cols = [name for name, _ in TABLES["projects"]]
    values = [row.get(c) for c in cols]
    placeholders = ",".join(["?"] * len(cols))
    conn.execute(
        f"INSERT INTO projects ({','.join(cols)}) VALUES ({placeholders})",
        values,
    )
    conn.commit()


def update_project_risk(
    conn: sqlite3.Connection,
    project_id: str,
    risk_level: str,
    risk_score: float,
    risk_reason: str,
    ai_summary: str,
) -> None:
    conn.execute(
        """
        UPDATE projects
        SET risk_level = ?, risk_score = ?, risk_reason = ?, ai_summary = ?
        WHERE project_id = ?
        """,
        (risk_level, risk_score, risk_reason, ai_summary, project_id),
    )
    conn.commit()


def insert_budget_total(conn: sqlite3.Connection, row: Dict[str, str]) -> None:
    cols = [name for name, _ in TABLES["budget_total"]]
    values = [row.get(c) for c in cols]
    placeholders = ",".join(["?"] * len(cols))
    conn.execute(
        f"INSERT INTO budget_total ({','.join(cols)}) VALUES ({placeholders})",
        values,
    )
    conn.commit()


def insert_budget_item(conn: sqlite3.Connection, row: Dict[str, str]) -> None:
    cols = [name for name, _ in TABLES["budget_item"]]
    values = [row.get(c) for c in cols]
    placeholders = ",".join(["?"] * len(cols))
    conn.execute(
        f"INSERT INTO budget_item ({','.join(cols)}) VALUES ({placeholders})",
        values,
    )
    conn.commit()


def insert_expense_detail(conn: sqlite3.Connection, row: Dict[str, str]) -> None:
    cols = [name for name, _ in TABLES["expense_detail"]]
    values = [row.get(c) for c in cols]
    placeholders = ",".join(["?"] * len(cols))
    conn.execute(
        f"INSERT INTO expense_detail ({','.join(cols)}) VALUES ({placeholders})",
        values,
    )
    conn.commit()
