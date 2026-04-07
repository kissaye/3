"""
Graph intelligence service for project-level explainability.

Provides:
- Project subgraph nodes/edges
- Explainable risk paths
- Recent timeline changes (default 30 days)
- Graph risk score and coverage metrics
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Dict, Iterable, List, Tuple

import pandas as pd

from db import query_df


STATUS_COLOR = {
    "ok": "#0f9f76",
    "warn": "#d97706",
    "err": "#d14343",
    "info": "#3a7ca5",
}

SEVERITY_WEIGHT = {"low": 1.0, "medium": 2.0, "high": 3.0}


def _safe_float(val: object, default: float = 0.0) -> float:
    try:
        return float(val)
    except Exception:
        return default


def _norm_status(raw: str) -> str:
    text = str(raw or "").strip().lower()
    if text in ("ok", "normal", "low", "valid", "completed", "closed"):
        return "ok"
    if text in ("warn", "warning", "medium", "pending", "in_review"):
        return "warn"
    if text in ("err", "error", "high", "failed", "overdue", "reversed"):
        return "err"
    return "info"


def _status_from_score(score: float, warn: float = 45.0, err: float = 70.0) -> str:
    if score >= err:
        return "err"
    if score >= warn:
        return "warn"
    return "ok"


def _parse_date(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:19], fmt)
        except Exception:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", ""))
    except Exception:
        return None


def _series_daily(df: pd.DataFrame, date_col: str, since_dt: datetime, days: int) -> Dict[str, int]:
    if df.empty or date_col not in df.columns:
        return {}
    out: Dict[str, int] = {}
    for raw in df[date_col].tolist():
        dt = _parse_date(raw)
        if not dt or dt < since_dt:
            continue
        d = dt.strftime("%Y-%m-%d")
        out[d] = out.get(d, 0) + 1
    return out


def _expense_issue_score(
    has_voucher: bool,
    has_mm: bool,
    hit_weights: float,
    exec_status: str,
) -> Tuple[float, List[str], str]:
    issues: List[str] = []
    score = 0.0
    if not has_voucher:
        score += 2.6
        issues.append("缺少凭证")
    if not has_mm:
        score += 1.9
        issues.append("缺少多模态证据")
    if hit_weights > 0:
        score += min(4.5, hit_weights * 1.35)
        issues.append("规则命中")
    if _norm_status(exec_status) == "warn":
        score += 1.2
        issues.append("执行率预警")
    status = "ok"
    if score >= 5.0:
        status = "err"
    elif score >= 2.4:
        status = "warn"
    return score, issues, status


def _add_node(nodes: List[dict], seen: set[str], node_id: str, payload: dict) -> None:
    if node_id in seen:
        return
    seen.add(node_id)
    nodes.append(payload)


def _top_rule_name(rule_rows: Iterable[dict]) -> str:
    top = ""
    best = -1.0
    for row in rule_rows:
        w = SEVERITY_WEIGHT.get(str(row.get("severity", "")).lower(), 1.0)
        if w > best:
            best = w
            top = str(row.get("rule_name", "")).strip() or str(row.get("rule_id", "")).strip()
    return top


def _build_paths(
    project_name: str,
    expense_rows: List[dict],
    expense_issue_map: Dict[str, dict],
    item_map: Dict[str, str],
) -> List[dict]:
    rows = []
    for expense in expense_rows:
        eid = str(expense.get("expense_id", ""))
        issue = expense_issue_map.get(eid, {})
        sev = float(issue.get("score", 0.0))
        if sev <= 0:
            continue
        issues = issue.get("issues", [])
        top_rule = issue.get("top_rule", "")
        item_name = item_map.get(str(expense.get("budget_item_id", "")), str(expense.get("cost_category", "")) or "预算项")
        path = [project_name, item_name, f"支出 {eid}"]
        if top_rule:
            path.append(f"规则 {top_rule}")
        rows.append(
            {
                "title": f"异常链路 {eid}",
                "severity_score": round(sev, 2),
                "severity": _status_from_score(sev * 12, warn=35, err=62),
                "reason": "；".join(issues) if issues else "需复核",
                "path": path,
                "expense_id": eid,
                "top_rule": top_rule,
            }
        )
    rows.sort(key=lambda x: x["severity_score"], reverse=True)
    return rows[:8]


def build_project_graph_payload(db_path: str, project_id: str, days: int = 30) -> Dict[str, object]:
    day_window = max(7, min(int(days or 30), 120))
    now = datetime.now()
    since_dt = now - timedelta(days=day_window - 1)

    proj_df = query_df(db_path, "SELECT * FROM projects WHERE project_id = ?", [project_id])
    if proj_df.empty:
        return {
            "project_id": project_id,
            "days": day_window,
            "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
            "nodes": [],
            "edges": [],
            "paths": [],
            "timeline": [],
            "metrics": {},
            "summary": ["项目不存在或不可见"],
        }

    budget_total = query_df(db_path, "SELECT * FROM budget_total WHERE project_id = ?", [project_id])
    budget_item = query_df(
        db_path,
        "SELECT * FROM budget_item WHERE budget_id IN (SELECT budget_id FROM budget_total WHERE project_id = ?)",
        [project_id],
    )
    expense = query_df(db_path, "SELECT * FROM expense_detail WHERE project_id = ?", [project_id])
    execution = query_df(db_path, "SELECT * FROM execution_rate WHERE project_id = ?", [project_id])
    vouchers = query_df(
        db_path,
        "SELECT * FROM voucher WHERE expense_id IN (SELECT expense_id FROM expense_detail WHERE project_id = ?)",
        [project_id],
    )
    structured = query_df(db_path, "SELECT * FROM evidence_structured WHERE project_id = ?", [project_id])
    rule_hits = query_df(db_path, "SELECT * FROM rule_hit_log WHERE project_id = ?", [project_id])
    approval = query_df(db_path, "SELECT * FROM project_approval_note WHERE project_id = ?", [project_id])
    ai = query_df(db_path, "SELECT * FROM ai_analysis WHERE project_id = ? ORDER BY created_at DESC LIMIT 1", [project_id])

    project = proj_df.iloc[0].to_dict()
    project_name = str(project.get("project_name", project_id))
    project_node_id = f"project:{project_id}"
    risk_level = str(project.get("risk_level", "auto")).lower()
    project_status = "ok" if risk_level in ("low", "auto") else ("warn" if risk_level == "medium" else "err")
    budget_status = "ok"
    if not execution.empty:
        overall = execution[execution["cost_category"] == "overall"] if "cost_category" in execution.columns else pd.DataFrame()
        if not overall.empty:
            row = overall.iloc[-1]
            budget_status = _norm_status(row.get("status", "normal"))
            if budget_status == "info":
                budget_status = "ok"

    nodes: List[dict] = []
    edges: List[dict] = []
    seen: set[str] = set()

    _add_node(
        nodes,
        seen,
        project_node_id,
        {
            "id": project_node_id,
            "label": project_name,
            "node_type": "project",
            "status": project_status,
            "color": STATUS_COLOR.get(project_status, STATUS_COLOR["info"]),
            "title": f"项目: {project_name}<br>风险等级: {project.get('risk_level', '--')}<br>状态: {project.get('status', '--')}",
        },
    )

    # Latest budget node
    budget_row = {}
    if not budget_total.empty:
        bt = budget_total.copy()
        bt["approval_dt"] = bt["approval_date"].apply(_parse_date)
        bt = bt.sort_values(by=["approval_dt", "budget_id"], ascending=False, na_position="last")
        budget_row = bt.iloc[0].to_dict()
        budget_id = str(budget_row.get("budget_id", ""))
        budget_node_id = f"budget:{budget_id}"
        approved_total = _safe_float(budget_row.get("approved_budget_total", 0))
        _add_node(
            nodes,
            seen,
            budget_node_id,
            {
                "id": budget_node_id,
                "label": f"预算 {budget_id[-6:]}",
                "node_type": "budget",
                "status": budget_status,
                "color": STATUS_COLOR.get(budget_status, STATUS_COLOR["info"]),
                "title": f"预算总额: {approved_total:.2f}",
            },
        )
        edges.append(
            {
                "source": project_node_id,
                "target": budget_node_id,
                "label": "has_budget",
                "status": "info",
            }
        )
    else:
        budget_node_id = f"budget:{project_id}:none"

    # Expense relationships
    voucher_count = vouchers.groupby("expense_id").size().to_dict() if not vouchers.empty else {}
    mm_count = structured.groupby("expense_id").size().to_dict() if not structured.empty else {}
    mm_conf = structured.groupby("expense_id")["confidence"].mean().to_dict() if not structured.empty else {}

    exec_map = {}
    if not execution.empty:
        ex = execution.copy()
        for _, row in ex.iterrows():
            cat = str(row.get("cost_category", ""))
            status = str(row.get("status", ""))
            exec_map[cat] = status

    # Rule map by expense
    rule_map: Dict[str, List[dict]] = {}
    if not rule_hits.empty:
        for _, row in rule_hits.iterrows():
            eid = str(row.get("expense_id", "") or "")
            rule_map.setdefault(eid, []).append(row.to_dict())

    item_name_map = {}
    if not budget_item.empty:
        spent_by_item = expense.groupby("budget_item_id")["amount"].sum().to_dict() if not expense.empty else {}
        for _, row in budget_item.iterrows():
            bid = str(row.get("budget_item_id", ""))
            cat = str(row.get("cost_category", ""))
            approved = _safe_float(row.get("approved_amount", 0))
            spent = _safe_float(spent_by_item.get(bid, 0))
            ratio = (spent / approved) if approved > 0 else 0
            status = "ok"
            if ratio > 1.1:
                status = "err"
            elif ratio > 0.9:
                status = "warn"
            node_id = f"item:{bid}"
            item_name_map[bid] = cat or bid
            _add_node(
                nodes,
                seen,
                node_id,
                {
                    "id": node_id,
                    "label": cat or bid,
                    "node_type": "budget_item",
                    "status": status,
                    "color": STATUS_COLOR.get(status, STATUS_COLOR["info"]),
                    "title": f"预算项: {cat}<br>审批额: {approved:.2f}<br>累计支出: {spent:.2f}",
                },
            )
            edges.append(
                {
                    "source": budget_node_id,
                    "target": node_id,
                    "label": "includes",
                    "status": _status_from_score(ratio * 100, warn=90, err=110),
                }
            )

    expense_issue_map: Dict[str, dict] = {}
    for _, row in expense.iterrows():
        eid = str(row.get("expense_id", ""))
        item_id = str(row.get("budget_item_id", ""))
        has_v = int(voucher_count.get(eid, 0)) > 0
        has_mm = int(mm_count.get(eid, 0)) > 0
        hits = rule_map.get(eid, [])
        hit_weight = sum(SEVERITY_WEIGHT.get(str(h.get("severity", "")).lower(), 1.0) for h in hits)
        exec_status = str(exec_map.get(str(row.get("cost_category", "")), "normal"))
        issue_score, issues, node_status = _expense_issue_score(has_v, has_mm, hit_weight, exec_status)
        top_rule = _top_rule_name(hits)
        expense_issue_map[eid] = {"score": issue_score, "issues": issues, "status": node_status, "top_rule": top_rule}

        expense_node = f"expense:{eid}"
        _add_node(
            nodes,
            seen,
            expense_node,
            {
                "id": expense_node,
                "label": f"支出 {eid[-6:]}",
                "node_type": "expense",
                "status": node_status,
                "color": STATUS_COLOR.get(node_status, STATUS_COLOR["info"]),
                "title": (
                    f"金额: {_safe_float(row.get('amount', 0)):.2f}<br>"
                    f"日期: {row.get('expense_date', '--')}<br>"
                    f"凭证: {'有' if has_v else '无'} / 多模态: {'有' if has_mm else '无'}"
                ),
            },
        )
        item_node_id = f"item:{item_id}" if item_id else ""
        src_node = item_node_id if (item_node_id and item_node_id in seen) else budget_node_id
        edges.append(
            {
                "source": src_node,
                "target": expense_node,
                "label": "spent",
                "status": node_status,
            }
        )

    # Voucher and evidence nodes
    for _, row in vouchers.iterrows():
        vid = str(row.get("voucher_id", ""))
        eid = str(row.get("expense_id", ""))
        node_status = "ok"
        reasonable = str(row.get("ai_reasonable", "")).lower()
        if reasonable in ("no", "false"):
            node_status = "err"
        elif reasonable in ("unknown", ""):
            node_status = "warn"
        node_id = f"voucher:{vid}"
        _add_node(
            nodes,
            seen,
            node_id,
            {
                "id": node_id,
                "label": f"凭证 {vid[-6:]}",
                "node_type": "voucher",
                "status": node_status,
                "color": STATUS_COLOR.get(node_status, STATUS_COLOR["info"]),
                "title": f"金额: {_safe_float(row.get('amount', 0)):.2f}<br>日期: {row.get('issue_date', '--')}",
            },
        )
        edges.append(
            {
                "source": f"expense:{eid}",
                "target": node_id,
                "label": "has_voucher",
                "status": node_status,
            }
        )

    for _, row in structured.iterrows():
        sid = str(row.get("structured_id", ""))
        eid = str(row.get("expense_id", ""))
        conf = _safe_float(row.get("confidence", 0))
        node_status = "ok" if conf >= 0.8 else ("warn" if conf >= 0.6 else "err")
        node_id = f"evidence:{sid}"
        _add_node(
            nodes,
            seen,
            node_id,
            {
                "id": node_id,
                "label": f"{row.get('evidence_type', 'evidence')} {sid[-6:]}",
                "node_type": "evidence",
                "status": node_status,
                "color": STATUS_COLOR.get(node_status, STATUS_COLOR["info"]),
                "title": f"场景: {row.get('scene_label', '--')}<br>置信度: {conf:.2f}",
            },
        )
        edges.append(
            {
                "source": f"expense:{eid}",
                "target": node_id,
                "label": "has_evidence",
                "status": node_status,
            }
        )

    # Rule hit nodes and edges
    for _, row in rule_hits.iterrows():
        hid = str(row.get("hit_id", ""))
        eid = str(row.get("expense_id", "") or "")
        sev = str(row.get("severity", "medium")).lower()
        node_status = "warn" if sev == "low" else ("warn" if sev == "medium" else "err")
        node_id = f"rule:{hid}"
        _add_node(
            nodes,
            seen,
            node_id,
            {
                "id": node_id,
                "label": str(row.get("rule_name", row.get("rule_id", "rule"))),
                "node_type": "rule_hit",
                "status": node_status,
                "color": STATUS_COLOR.get(node_status, STATUS_COLOR["info"]),
                "title": f"规则ID: {row.get('rule_id', '--')}<br>级别: {sev}<br>时间: {row.get('created_at', '--')}",
            },
        )
        src = f"expense:{eid}" if eid else project_node_id
        edges.append({"source": src, "target": node_id, "label": "hit_rule", "status": node_status})

    # Approval nodes (for timeline and process context)
    for _, row in approval.tail(20).iterrows():
        nid = str(row.get("note_id", ""))
        stage = str(row.get("stage", "approval"))
        node_status = "ok" if stage == "closed" else ("warn" if stage == "rectification" else "info")
        node_id = f"approval:{nid}"
        _add_node(
            nodes,
            seen,
            node_id,
            {
                "id": node_id,
                "label": f"审批 {stage}",
                "node_type": "approval",
                "status": node_status,
                "color": STATUS_COLOR.get(node_status, STATUS_COLOR["info"]),
                "title": f"决策: {row.get('decision', '--')}<br>角色: {row.get('actor_role', '--')}<br>时间: {row.get('created_at', '--')}",
            },
        )
        edges.append({"source": project_node_id, "target": node_id, "label": "approval_note", "status": node_status})

    # Metrics
    expense_count = int(len(expense))
    voucher_cov = (len([1 for eid in expense["expense_id"].tolist() if voucher_count.get(str(eid), 0) > 0]) / max(expense_count, 1)) if expense_count else 0.0
    mm_cov = (len([1 for eid in expense["expense_id"].tolist() if mm_count.get(str(eid), 0) > 0]) / max(expense_count, 1)) if expense_count else 0.0
    completeness = (voucher_cov * 0.55 + mm_cov * 0.45) * 100.0

    weighted_hits = 0.0
    for _, row in rule_hits.iterrows():
        weighted_hits += SEVERITY_WEIGHT.get(str(row.get("severity", "medium")).lower(), 1.0)
    anomaly_density = min(100.0, (weighted_hits / max(expense_count, 1)) * 20.0) if expense_count else 0.0

    anomaly_baseline = _safe_float(ai.iloc[0].get("anomaly_score", 0.0), 0.0) if not ai.empty else 0.0
    graph_risk_score = max(0.0, min(100.0, anomaly_density * 0.45 + (100.0 - completeness) * 0.35 + anomaly_baseline * 0.20))
    graph_status = _status_from_score(graph_risk_score)

    status_count = {"ok": 0, "warn": 0, "err": 0, "info": 0}
    for n in nodes:
        st = str(n.get("status", "info"))
        status_count[st] = status_count.get(st, 0) + 1

    # Explainable paths
    paths = _build_paths(project_name, expense.to_dict(orient="records"), expense_issue_map, item_name_map)

    # Timeline (recent changes)
    daily_exp = _series_daily(expense, "expense_date", since_dt, day_window)
    daily_vou = _series_daily(vouchers, "issue_date", since_dt, day_window)
    daily_evd = _series_daily(structured, "created_at", since_dt, day_window)
    daily_hit = _series_daily(rule_hits, "created_at", since_dt, day_window)
    daily_app = _series_daily(approval, "created_at", since_dt, day_window)

    timeline = []
    for i in range(day_window):
        d = (since_dt + timedelta(days=i)).strftime("%Y-%m-%d")
        exp_n = int(daily_exp.get(d, 0))
        vou_n = int(daily_vou.get(d, 0))
        evd_n = int(daily_evd.get(d, 0))
        hit_n = int(daily_hit.get(d, 0))
        app_n = int(daily_app.get(d, 0))
        gap = max(exp_n - vou_n, 0) + max(exp_n - evd_n, 0)
        signal = min(100, hit_n * 22 + gap * 12 + app_n * 2)
        timeline.append(
            {
                "date": d,
                "new_expenses": exp_n,
                "new_vouchers": vou_n,
                "new_evidence": evd_n,
                "rule_hits": hit_n,
                "approval_notes": app_n,
                "risk_signal": signal,
                "status": _status_from_score(signal, warn=35, err=65),
            }
        )

    summary = [
        f"图谱节点 {len(nodes)} 个，关系 {len(edges)} 条。",
        f"凭证覆盖率 {voucher_cov * 100:.1f}%，多模态覆盖率 {mm_cov * 100:.1f}%。",
        f"图谱风险分 {graph_risk_score:.1f}（{graph_status}）。",
    ]

    return {
        "project_id": project_id,
        "project_name": project_name,
        "days": day_window,
        "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "nodes": nodes,
        "edges": edges,
        "paths": paths,
        "timeline": timeline,
        "metrics": {
            "graph_risk_score": round(graph_risk_score, 2),
            "graph_status": graph_status,
            "completeness_score": round(completeness, 2),
            "anomaly_density": round(anomaly_density, 2),
            "voucher_coverage": round(voucher_cov, 4),
            "multimodal_coverage": round(mm_cov, 4),
            "weighted_rule_hits": round(weighted_hits, 2),
            "nodes_total": len(nodes),
            "edges_total": len(edges),
            "nodes_by_status": status_count,
        },
        "summary": summary,
        "legend": [
            {"status": "ok", "label": "正常", "color": STATUS_COLOR["ok"]},
            {"status": "warn", "label": "预警", "color": STATUS_COLOR["warn"]},
            {"status": "err", "label": "异常", "color": STATUS_COLOR["err"]},
            {"status": "info", "label": "信息", "color": STATUS_COLOR["info"]},
        ],
    }
