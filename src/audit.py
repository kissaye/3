"""
Audit workflow: create cases, update status, and add logs.
"""
from __future__ import annotations

from datetime import datetime

import sqlite3


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def create_case(
    conn: sqlite3.Connection,
    case_id: str,
    project_id: str,
    expense_id: str,
    summary: str,
    owner_role: str,
    status: str = "pending",
    stage: str = "approval",
    assignee_role: str = "",
    assignee_id: str = "",
    sla_due: str = "",
    priority: str = "normal",
) -> None:
    conn.execute(
        """
        INSERT INTO audit_case (
            case_id, project_id, expense_id, status, stage, created_at, updated_at,
            summary, owner_role, assignee_role, assignee_id, sla_due, priority, last_action
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            case_id,
            project_id,
            expense_id,
            status,
            stage,
            _now(),
            _now(),
            summary,
            owner_role,
            assignee_role,
            assignee_id,
            sla_due,
            priority,
            "create",
        ),
    )
    conn.commit()


def update_case_status(
    conn: sqlite3.Connection,
    case_id: str,
    status: str,
    stage: str | None = None,
    assignee_role: str | None = None,
    assignee_id: str | None = None,
    sla_due: str | None = None,
    priority: str | None = None,
    last_action: str | None = None,
) -> None:
    sets = ["status = ?", "updated_at = ?"]
    params = [status, _now()]
    if stage is not None:
        sets.append("stage = ?")
        params.append(stage)
    if assignee_role is not None:
        sets.append("assignee_role = ?")
        params.append(assignee_role)
    if assignee_id is not None:
        sets.append("assignee_id = ?")
        params.append(assignee_id)
    if sla_due is not None:
        sets.append("sla_due = ?")
        params.append(sla_due)
    if priority is not None:
        sets.append("priority = ?")
        params.append(priority)
    if last_action is not None:
        sets.append("last_action = ?")
        params.append(last_action)

    params.append(case_id)
    conn.execute(f"UPDATE audit_case SET {', '.join(sets)} WHERE case_id = ?", params)
    conn.commit()


def add_log(conn: sqlite3.Connection, log_id: str, case_id: str, action: str, note: str, actor_role: str) -> None:
    conn.execute(
        """
        INSERT INTO audit_log (log_id, case_id, action, note, actor_role, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (log_id, case_id, action, note, actor_role, _now()),
    )
    conn.commit()
