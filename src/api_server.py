"""
FastAPI server for the HTML frontend (serves static files + JSON APIs).
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from uuid import uuid4

import pandas as pd
import yaml
from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

SRC_DIR = os.path.dirname(__file__)
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from analytics import build_analysis_report, build_optimization_plan
from access_control import log_action
from audit import add_log, create_case, update_case_status
from db import (
    connect,
    init_db,
    insert_budget_item,
    insert_budget_total,
    insert_expense_detail,
    insert_project,
    query_df,
    replace_table,
    upsert_table,
)
from build_knowledge_base import build_kb
from digital_twin import build_finance_snapshots
from etl import run_ingestion
from graph_service import build_project_graph_payload
from multimodal_processor import enrich_with_ai, extract_evidence
from knowledge_base import load_knowledge_base, retrieve_knowledge
from rule_engine import run_rule_engine
from utils import ensure_dir, hash_text, load_config, save_csv


PROJECT_STATUS_LABELS = {
    "ongoing": "在研",
    "completed": "已结题",
    "paused": "暂停",
}
PROJECT_TYPE_LABELS = {
    "research": "科研",
    "teaching": "教学",
    "innovation": "大创",
    "other": "其他",
}
RISK_LEVEL_LABELS = {
    "low": "低",
    "medium": "中",
    "high": "高",
    "auto": "待评估",
}
FUND_PROFILE_LABELS = {
    "research_competition": "research/competition",
    "research_special_funds": "research/special-funds",
    "equipment_procurement": "equipment/procurement",
    "infrastructure": "infrastructure",
    "infrastructure_renovation": "infrastructure/renovation",
    "operations": "operations",
    "operations_high_frequency": "operations/high-frequency",
}
AI_KPI_LABELS = {
    "economic": "经济维度评分",
    "efficiency": "效率维度评分",
    "effectiveness": "效益维度评分",
    "strategic": "战略契合度评分",
    "validity_ratio": "有效支出占比",
    "missing_voucher_ratio": "缺失凭证比例",
    "missing_multimodal_ratio": "缺失多模态比例",
    "ai_summary": "AI分析结论",
}
AI_ANOMALY_LABELS = {
    "exec_dev": "执行率偏离",
    "missing_voucher_ratio": "缺失凭证比例",
    "missing_multimodal_ratio": "缺失多模态比例",
    "latest_spend": "最近月份支出",
    "spend_z": "支出异常Z值",
}
COST_CATEGORY_LABELS = {
    "personnel": "人员经费",
    "equipment": "设备采购费",
    "travel": "差旅交通费",
    "meeting": "会议/活动费",
    "office": "办公/耗材费",
    "manual": "手工录入",
}
PAY_METHOD_LABELS = {
    "bank": "银行转账",
    "card": "公务卡",
    "cash": "现金",
    "manual": "手工录入",
}
EXPENSE_STATUS_LABELS = {
    "valid": "有效",
    "adjusted": "调整",
    "reversed": "退回",
}
VOUCHER_TYPE_LABELS = {
    "invoice": "发票",
    "approval": "审批截图",
    "bank_record": "银行记录",
    "upload": "上传文件",
}
EXEC_STATUS_LABELS = {"normal": "正常", "warning": "预警"}
AUDIT_STATUS_LABELS = {"pending": "待处理", "in_review": "整改中", "closed": "已关闭"}
STAGE_LABELS = {"approval": "审批", "rectification": "整改", "closed": "关闭"}
PRIORITY_LABELS = {"low": "低", "normal": "中", "high": "高"}
PROCESS_EVENT_LABELS = {
    "notice_sent": "审计通知已送达",
    "audit_start": "审计实施开始",
    "opinion_requested": "征求意见稿已发送",
    "opinion_received": "意见反馈已收到",
}
PROCESS_EVENT_ORDER = ["notice_sent", "audit_start", "opinion_requested", "opinion_received"]
AUDIT_ACTION_LABELS = {
    "create": "创建",
    "pending": "待处理",
    "in_review": "整改中",
    "closed": "已关闭",
    "提交审批": "提交审批",
    "审核通过": "审核通过",
    "要求整改": "要求整改",
    "整改完成": "整改完成",
    "关闭": "关闭",
}
SLA_STATUS_LABELS = {"ok": "正常", "warn": "预警", "overdue": "超期", "unknown": "未知"}
TABLE_LABELS = {
    "projects": "项目基础信息",
    "budget_total": "预算总表",
    "budget_item": "预算分项",
    "expense_detail": "支出明细",
    "voucher": "凭证",
    "multimodal_evidence": "多模态证据",
    "audit_hash": "存证哈希",
    "audit_chain_event": "存证链事件",
    "execution_rate": "执行率",
    "audit_case": "审计案例",
    "audit_log": "审计日志",
    "finance_snapshot": "财政镜像",
    "ai_analysis": "AI分析",
    "resource_optimization": "资源优化",
    "action_log": "行为日志",
    "data_governance": "数据治理",
    "governance_decision": "治理决策",
    "etl_state": "同步状态",
    "budget_adjustment_history": "预算调整历史",
    "project_approval_note": "审批备注历史",
    "process_deadline_event": "流程时限事件",
    "rule_library_meta": "规则库元信息",
    "rule_hit_log": "规则命中日志",
    "rule_review_task": "规则人工复核任务",
    "sync_job_log": "同步任务日志",
    "evidence_structured": "结构化多模态证据",
}
CSV_EXPORT_MAP = {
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
    "audit_case": "audit_case.csv",
    "audit_log": "audit_log.csv",
    "action_log": "action_log.csv",
    "data_governance": "data_governance.csv",
    "governance_decision": "governance_decision.csv",
    "etl_state": "etl_state.csv",
    "budget_adjustment_history": "budget_adjustment_history.csv",
    "project_approval_note": "project_approval_note.csv",
    "process_deadline_event": "process_deadline_event.csv",
    "rule_library_meta": "rule_library_meta.csv",
    "rule_hit_log": "rule_hit_log.csv",
    "rule_review_task": "rule_review_task.csv",
    "sync_job_log": "sync_job_log.csv",
    "evidence_structured": "evidence_structured.csv",
}

PIPL_LEGAL_BASIS = "《个人信息保护法》第6、13、17、24、28、29、44条"
REVIEW_STATUS_MAP = {"approve": "approved", "reject": "rejected", "override": "overridden"}


BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
REPORTS_DIR = os.path.join(BASE_DIR, "reports")
CONFIG_PATH = os.path.join(BASE_DIR, "configs", "app_config.yaml")
APP_CONFIG = load_config(CONFIG_PATH)


def _resolve_db_path(cfg: dict) -> str:
    db_path = cfg.get("storage", {}).get("sqlite_path", "data/app.db")
    return db_path if os.path.isabs(db_path) else os.path.join(BASE_DIR, db_path)


def _safe_join_under_base(base_dir: str, rel_path: str) -> str:
    rel = str(rel_path or "").strip().replace("\\", "/")
    candidate = os.path.normpath(os.path.join(base_dir, rel))
    base_norm = os.path.normpath(base_dir)
    if not (candidate == base_norm or candidate.startswith(base_norm + os.sep)):
        raise HTTPException(status_code=400, detail="invalid path")
    return candidate


DB_PATH = _resolve_db_path(APP_CONFIG)
init_db(DB_PATH)

app = FastAPI(title="Campus Governance API")

app.mount("/assets", StaticFiles(directory=os.path.join(FRONTEND_DIR, "assets")), name="assets")
app.mount("/image", StaticFiles(directory=os.path.join(FRONTEND_DIR, "image")), name="image")
app.mount("/bigModel", StaticFiles(directory=os.path.join(FRONTEND_DIR, "bigModel")), name="bigModel")
app.mount("/reports", StaticFiles(directory=REPORTS_DIR), name="reports")

RULE_LIBRARY_PATH = os.path.join(BASE_DIR, "configs", "rule_library.yaml")
POLICY_REFERENCE_PATH = os.path.join(BASE_DIR, "configs", "policy_reference.yaml")
KNOWLEDGE_RAW_DIR = os.path.join(BASE_DIR, "data", "knowledge_raw")
KNOWLEDGE_FILE_EXTS = {".txt", ".md", ".docx", ".pdf", ".csv"}
ROLE_ALIASES = {"project_lead": "owner", "leader": "owner"}
ADAPTER_GROUPS = {
    "project_adapter": ["projects_csv"],
    "finance_adapter": ["budget_total_csv", "budget_item_csv", "expense_detail_csv", "voucher_csv", "multimodal_csv"],
}
RULE_SEVERITY_SCORE = {"low": 1, "medium": 2, "high": 3}
ROLE_LEVEL_SCORE = {"owner": 1, "dean": 2, "auditor": 3}
ROLE_TEXT = {"owner": "项目负责人", "dean": "院系负责人", "auditor": "校级审计"}
ROLE_DEFAULT = "auditor"
ANALYSIS_JOBS: dict[str, dict] = {}
ANALYSIS_JOBS_LOCK = threading.Lock()
ANALYSIS_JOB_MAX = 120


def _default_rule_library() -> dict:
    return {
        "version": "v1.2.0",
        "updated_at": _now(),
        "updated_by": "system",
        "rules": [
            {
                "rule_id": "R_EXECUTION_DEVIATION",
                "name": "执行率偏离预警",
                "enabled": True,
                "severity": "medium",
                "keywords": ["执行率", "偏离", "超支", "预算不足", "预算超支"],
                "steps": ["核对预算与执行率", "核验近期支出峰值", "输出整改计划与复核节点"],
                "risk_points": ["预算偏离", "超支风险"],
                "evidence": ["budget_total", "budget_item", "expense_detail", "execution_rate"],
                "suggestion": "触发预算复核，并将异常分项纳入整改工单。",
            },
            {
                "rule_id": "R_VOUCHER_INTEGRITY",
                "name": "凭证完整性核验",
                "enabled": True,
                "severity": "high",
                "keywords": ["凭证", "发票", "缺失", "票据", "报销"],
                "steps": ["统计缺失率", "关联审批链", "补证后再发起结项"],
                "risk_points": ["凭证缺失", "审批链断裂"],
                "evidence": ["voucher", "expense_detail", "audit_hash"],
                "suggestion": "缺失凭证项需先整改后复核。",
            },
            {
                "rule_id": "R_MULTIMODAL_CONSISTENCY",
                "name": "多模态一致性核验",
                "enabled": True,
                "severity": "medium",
                "keywords": ["多模态", "图片", "音频", "会议", "证据"],
                "steps": ["校验证据覆盖", "提取关键词比对主题", "记录核验结论"],
                "risk_points": ["活动证据不足", "证据与支出不一致"],
                "evidence": ["multimodal_evidence", "evidence_structured", "expense_detail"],
                "suggestion": "补充现场证据并形成结构化条目。",
            },
            {
                "rule_id": "R_EXECUTION_PROGRESS_MISMATCH",
                "name": "执行率与进度偏离",
                "enabled": True,
                "severity": "high",
                "keywords": ["执行进度", "项目周期", "滞后", "突击花钱", "偏差20"],
                "steps": ["计算时间进度", "比对执行率与进度偏差", "触发阶段预警"],
                "risk_points": ["执行期>=75%且执行率<30%", "执行期<50%且执行率>90%", "偏差>20个百分点"],
                "evidence": ["projects", "budget_total", "expense_detail", "execution_rate"],
                "suggestion": "要求提交阶段说明，必要时冻结非必要支出。",
            },
            {
                "rule_id": "R_AMOUNT_APPROVAL_TIER",
                "name": "分级审批金额阈值",
                "enabled": True,
                "severity": "high",
                "keywords": ["50万", "100万", "分级审批", "审批权限", "升级审批"],
                "steps": ["按单笔金额匹配审批层级", "校验提交角色", "不满足时写入升级备注"],
                "risk_points": ["50-100万元未升级审批", ">=100万元缺少校级审批"],
                "evidence": ["expense_detail", "project_approval_note", "audit_case"],
                "suggestion": "触发升级审批流程并进入跟踪。",
            },
            {
                "rule_id": "R_COST_CATEGORY_REDLINE",
                "name": "支出科目红线规则",
                "enabled": True,
                "severity": "medium",
                "keywords": ["设备费", "差旅费", "劳务费", "合作费", "红线"],
                "steps": ["按科目核验合规性", "命中红线自动打标", "输出科目整改清单"],
                "risk_points": ["与任务书无关支出", "虚构会议/差旅", "无资质外协"],
                "evidence": ["expense_detail", "voucher", "multimodal_evidence", "evidence_structured"],
                "suggestion": "未完成整改前不得关闭案例。",
            },
            {
                "rule_id": "R_DYNAMIC_SIGMA_ANOMALY",
                "name": "动态波动阈值",
                "enabled": True,
                "severity": "medium",
                "keywords": ["sigma", "动态阈值", "月度支出", "波动"],
                "steps": ["按月聚合支出", "计算均值与标准差", "识别2σ/3σ异常"],
                "risk_points": ["月支出>均值+3σ", "月支出>均值+2σ"],
                "evidence": ["expense_detail", "execution_rate"],
                "suggestion": "要求补充阶段说明并执行复核。",
            },
            {
                "rule_id": "R_CHAIN_INTEGRITY",
                "name": "存证链完整性",
                "enabled": True,
                "severity": "high",
                "keywords": ["链路", "哈希", "篡改", "区块", "完整性"],
                "steps": ["重算区块哈希", "校验高度连续", "失败时禁止结项"],
                "risk_points": ["前向哈希不一致", "区块哈希不一致", "缺失链事件"],
                "evidence": ["audit_hash", "audit_chain_event", "voucher", "multimodal_evidence"],
                "suggestion": "链路失败时自动进入整改工单。",
            },
        ],
    }


def _default_policy_reference() -> dict:
    return {
        "version": "v1.2.0",
        "updated_at": _now(),
        "updated_by": "system",
        "approval_thresholds": [
            {"min_amount": 0, "max_amount": 500000, "required_role": "owner", "required_role_label": "项目负责人审批", "source": "高校制度对照"},
            {"min_amount": 500000, "max_amount": 1000000, "required_role": "dean", "required_role_label": "院系负责人审批", "source": "高校制度对照"},
            {"min_amount": 1000000, "max_amount": None, "required_role": "auditor", "required_role_label": "校级审批", "source": "高校制度对照"},
        ],
        "process_rules": [
            {"rule": "审计通知书提前送达", "threshold": ">=3个工作日", "source": "华中科技大学/西南大学"},
            {"rule": "审计报告征求意见反馈", "threshold": "<=10个工作日", "source": "华中科技大学/西南大学"},
            {"rule": "结题决算审签提前报送", "threshold": ">=10个工作日", "source": "华中科技大学"},
        ],
        "expense_rules": [
            {"cost_category": "equipment", "cost_category_label": "设备费", "audit_focus": "任务书相关、采购验收、凭证齐全", "redline": "未验收报销/虚构采购"},
            {"cost_category": "office", "cost_category_label": "材料/耗材", "audit_focus": "入库领用记录、与课题相关", "redline": "生活用品列支"},
            {"cost_category": "manual", "cost_category_label": "测试加工/合作/其他", "audit_focus": "合同、资质、成果支撑", "redline": "无资质外协/虚假合同"},
            {"cost_category": "personnel", "cost_category_label": "劳务/专家费", "audit_focus": "对象合规、银行转账、工作量证明", "redline": "在职违规领劳务/冒名套取"},
            {"cost_category": "travel", "cost_category_label": "差旅/会议费", "audit_focus": "人员真实性、标准合规、会议证据链", "redline": "虚构差旅/会议"},
            {"cost_category": "meeting", "cost_category_label": "会议活动费", "audit_focus": "参会真实性、议程一致性、证据链完整", "redline": "虚构会议、重复报销"},
        ],
        "algorithm_thresholds": [
            {"metric": "执行期>=75% 且执行率<30%", "level": "red", "note": "严重滞后"},
            {"metric": "执行期<50% 且执行率>90%", "level": "red", "note": "突击花钱"},
            {"metric": "|执行率-时间进度|>20个百分点", "level": "yellow", "note": "进度偏离"},
            {"metric": "|实际-预算|/预算>=30%", "level": "red", "note": "预算重大偏离"},
            {"metric": "|实际-预算|/预算>=15%", "level": "yellow", "note": "预算一般偏离"},
            {"metric": "设备费执行率>110%", "level": "red", "note": "设备从严控制"},
            {"metric": "当月支出>均值+3σ", "level": "red", "note": "小概率异常波动"},
            {"metric": "当月支出>均值+2σ", "level": "yellow", "note": "波动预警"},
        ],
        "university_cases": [
            "西北大学：50万/100万分级审批",
            "华中科技大学：审计通知3日、反馈10日",
            "西南大学：科研审计协同与程序化",
            "浙江大学：风险指标库与前置预警",
        ],
    }


def _normalize_policy_reference(payload: dict | None) -> dict:
    def _merge_list_dict(primary: list, fallback: list, key: str) -> list:
        out: dict[str, dict] = {}
        for row in fallback:
            if isinstance(row, dict):
                k = str(row.get(key, "")).strip()
                if k:
                    out[k] = dict(row)
        for row in primary:
            if isinstance(row, dict):
                k = str(row.get(key, "")).strip()
                if k:
                    out[k] = dict(row)
        return list(out.values())

    base = _default_policy_reference()
    data = payload if isinstance(payload, dict) else {}
    out = dict(base)
    for key in ("approval_thresholds", "process_rules", "expense_rules", "algorithm_thresholds", "university_cases"):
        val = data.get(key)
        if isinstance(val, list) and val:
            out[key] = val
    # Keep teammate-maintained custom rules, but fill missing baseline categories/thresholds.
    out["expense_rules"] = _merge_list_dict(
        out.get("expense_rules", []),
        base.get("expense_rules", []),
        "cost_category",
    )
    out["algorithm_thresholds"] = _merge_list_dict(
        out.get("algorithm_thresholds", []),
        base.get("algorithm_thresholds", []),
        "metric",
    )
    out["version"] = str(data.get("version") or base["version"])
    out["updated_at"] = str(data.get("updated_at") or _now())
    out["updated_by"] = str(data.get("updated_by") or "system")
    return out


def _load_policy_reference() -> dict:
    if not os.path.exists(POLICY_REFERENCE_PATH):
        ref = _default_policy_reference()
        with open(POLICY_REFERENCE_PATH, "w", encoding="utf-8") as f:
            yaml.safe_dump(ref, f, allow_unicode=True, sort_keys=False)
        return ref
    try:
        with open(POLICY_REFERENCE_PATH, "r", encoding="utf-8") as f:
            payload = yaml.safe_load(f) or {}
        return _normalize_policy_reference(payload)
    except Exception:
        return _default_policy_reference()


def _save_policy_reference(reference: dict) -> dict:
    normalized = _normalize_policy_reference(reference)
    with open(POLICY_REFERENCE_PATH, "w", encoding="utf-8") as f:
        yaml.safe_dump(normalized, f, allow_unicode=True, sort_keys=False)
    return normalized


def _required_approval_role(amount: float, policy_ref: dict | None = None) -> tuple[str, str]:
    ref = policy_ref if isinstance(policy_ref, dict) else _load_policy_reference()
    rules = ref.get("approval_thresholds", [])
    selected_role = "owner"
    selected_label = ROLE_TEXT.get(selected_role, selected_role)
    if not isinstance(rules, list):
        return selected_role, selected_label
    amount = max(0.0, float(amount or 0.0))
    best_min = -1.0
    for row in rules:
        if not isinstance(row, dict):
            continue
        min_amount = _safe_float(row.get("min_amount", 0))
        max_raw = row.get("max_amount")
        max_amount = None if max_raw in (None, "", "null") else _safe_float(max_raw)
        if amount < min_amount:
            continue
        if max_amount is not None and amount >= max_amount:
            continue
        if min_amount >= best_min:
            role = str(row.get("required_role", "owner")).strip() or "owner"
            selected_role = role if role in ROLE_LEVEL_SCORE else "owner"
            selected_label = str(row.get("required_role_label", ROLE_TEXT.get(selected_role, selected_role))).strip() or ROLE_TEXT.get(selected_role, selected_role)
            best_min = min_amount
    return selected_role, selected_label


def _parse_dt_flexible(value: object) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    raw = text.replace("T", " ")
    if len(raw) == 16:
        raw = raw + ":00"
    if len(raw) > 19:
        raw = raw[:19]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d"):
        try:
            return datetime.strptime(raw, fmt)
        except Exception:
            continue
    return None


def _business_days_between(start_dt: Optional[datetime], end_dt: Optional[datetime]) -> int:
    if start_dt is None or end_dt is None:
        return 0
    s = start_dt.date()
    e = end_dt.date()
    sign = 1
    if e < s:
        s, e = e, s
        sign = -1
    count = 0
    cur = s
    while cur < e:
        if cur.weekday() < 5:
            count += 1
        cur = cur + timedelta(days=1)
    return count * sign


def _add_business_days(start_dt: datetime, days: int) -> datetime:
    cur = start_dt
    left = abs(int(days))
    step = 1 if days >= 0 else -1
    while left > 0:
        cur = cur + timedelta(days=step)
        if cur.weekday() < 5:
            left -= 1
    return cur


def _resolve_process_deadline_thresholds(policy_ref: dict | None = None) -> tuple[int, int]:
    ref = policy_ref if isinstance(policy_ref, dict) else _load_policy_reference()
    process_rules = ref.get("process_rules", [])
    notice_min_days = 3
    feedback_max_days = 10
    if not isinstance(process_rules, list):
        return notice_min_days, feedback_max_days
    for row in process_rules:
        if not isinstance(row, dict):
            continue
        text = f"{row.get('rule', '')} {row.get('threshold', '')}"
        nums = re.findall(r"\d+", text)
        if not nums:
            continue
        val = int(nums[0])
        if ("通知" in text and "提前" in text) or ("送达" in text and "审计" in text):
            notice_min_days = max(1, val)
        if ("征求意见" in text) or ("反馈" in text and "工作日" in text):
            feedback_max_days = max(1, val)
    return notice_min_days, feedback_max_days


def _output_data_dir_abs() -> str:
    data_dir = APP_CONFIG.get("output", {}).get("data_dir", "data")
    if not os.path.isabs(data_dir):
        data_dir = os.path.join(BASE_DIR, data_dir)
    ensure_dir(data_dir)
    return data_dir


def _empty_process_scan_result(notice_min_days: int = 3, feedback_max_days: int = 10) -> dict:
    return {
        "rules": {"notice_min_days": int(notice_min_days), "feedback_max_days": int(feedback_max_days)},
        "summary": {"projects": 0, "checks": 0, "overdue": 0, "warn": 0, "ok": 0, "unknown": 0},
        "items": [],
        "tasks": {"created": 0, "skipped": 0, "cases": [], "skipped_rows": [], "by_priority": {"high": 0, "normal": 0, "low": 0}},
    }


def _merge_process_scan_results(results: list[dict], default_rules: tuple[int, int] | None = None) -> dict:
    notice_min, feedback_max = default_rules if default_rules else (3, 10)
    merged = _empty_process_scan_result(notice_min, feedback_max)
    for row in results:
        if not isinstance(row, dict):
            continue
        rules = row.get("rules", {})
        if isinstance(rules, dict):
            merged["rules"]["notice_min_days"] = int(rules.get("notice_min_days", merged["rules"]["notice_min_days"]))
            merged["rules"]["feedback_max_days"] = int(rules.get("feedback_max_days", merged["rules"]["feedback_max_days"]))
        summary = row.get("summary", {})
        if isinstance(summary, dict):
            for key in ("projects", "checks", "overdue", "warn", "ok", "unknown"):
                merged["summary"][key] += int(summary.get(key, 0) or 0)
        items = row.get("items", [])
        if isinstance(items, list):
            merged["items"].extend(items)
        tasks = row.get("tasks", {})
        if isinstance(tasks, dict):
            merged["tasks"]["created"] += int(tasks.get("created", 0) or 0)
            merged["tasks"]["skipped"] += int(tasks.get("skipped", 0) or 0)
            if isinstance(tasks.get("cases"), list):
                merged["tasks"]["cases"].extend(tasks.get("cases"))
            if isinstance(tasks.get("skipped_rows"), list):
                merged["tasks"]["skipped_rows"].extend(tasks.get("skipped_rows"))
            bp = tasks.get("by_priority", {}) if isinstance(tasks.get("by_priority", {}), dict) else {}
            for key in ("high", "normal", "low"):
                merged["tasks"]["by_priority"][key] += int(bp.get(key, 0) or 0)
    return merged


def _scoped_project_ids(role_val: str, user_id: str, dept_id: str, project_id: Optional[str] = None) -> list[str]:
    projects = query_df(DB_PATH, "SELECT project_id, leader_id, dept_id FROM projects")
    projects = _filter_projects_for_role(projects, role_val, user_id, dept_id)
    if projects.empty:
        return []
    if project_id:
        projects = projects[projects["project_id"].astype(str) == str(project_id)]
    return sorted(set(projects["project_id"].astype(str).tolist()))


def _scan_process_deadlines_scoped(
    role_val: str,
    user_id: str,
    dept_id: str,
    project_id: Optional[str] = None,
    create_tasks: bool = False,
) -> dict:
    notice_min_days, feedback_max_days = _resolve_process_deadline_thresholds(_load_policy_reference())
    if role_val == "auditor":
        return _scan_process_deadlines(project_id=project_id, create_tasks=create_tasks, actor_role=role_val)

    allowed_ids = _scoped_project_ids(role_val, user_id, dept_id, project_id=project_id)
    if not allowed_ids:
        return _empty_process_scan_result(notice_min_days, feedback_max_days)
    results = [
        _scan_process_deadlines(project_id=pid, create_tasks=create_tasks, actor_role=role_val) for pid in allowed_ids
    ]
    return _merge_process_scan_results(results, default_rules=(notice_min_days, feedback_max_days))


def _priority_level_from_score(score: int) -> str:
    if score >= 80:
        return "high"
    if score >= 55:
        return "normal"
    return "low"


def _priority_score_from_item(item: dict) -> int:
    status = str(item.get("status", "")).strip().lower()
    rule_id = str(item.get("rule_id", "")).strip().upper()
    coverage = _safe_float(item.get("coverage_score", 100), 100)
    missing_total = int(_safe_float(item.get("missing_total", 0), 0))

    base = 40
    if status == "overdue":
        base = 78
    elif status == "warn":
        base = 58
    elif status == "ok":
        base = 30
    elif status == "unknown":
        base = 42

    if rule_id == "PROC_FEEDBACK_10WD":
        base += 5
    if rule_id == "PROC_EVIDENCE_COVERAGE":
        base += int(max(0, 90 - coverage) * 0.45)
        base += min(15, missing_total)

    return max(0, min(100, int(base)))


def _scan_process_deadlines(project_id: Optional[str] = None, create_tasks: bool = True, actor_role: str = "auditor") -> dict:
    policy_ref = _load_policy_reference()
    base_notice_min_days, base_feedback_max_days = _resolve_process_deadline_thresholds(policy_ref)

    project_sql = "SELECT project_id FROM projects"
    project_params: list[object] = []
    if project_id:
        project_sql += " WHERE project_id = ?"
        project_params.append(project_id)
    project_df = query_df(DB_PATH, project_sql, project_params)
    if project_df.empty:
        return _empty_process_scan_result(base_notice_min_days, base_feedback_max_days)
    project_ids = sorted(set(project_df["project_id"].astype(str).tolist()))

    sql = "SELECT * FROM process_deadline_event"
    params: list[object] = []
    if project_id:
        sql += " WHERE project_id = ?"
        params.append(project_id)
    sql += " ORDER BY event_time ASC, created_at ASC"
    events_df = query_df(DB_PATH, sql, params)
    if not events_df.empty:
        events_df = events_df.copy()
        events_df["parsed_event_time"] = events_df["event_time"].apply(_parse_dt_flexible)
        events_df = events_df[events_df["parsed_event_time"].notna()]

    latest_map: dict[tuple[str, str], dict] = {}
    if not events_df.empty:
        for _, row in events_df.iterrows():
            pid = str(row.get("project_id", "")).strip()
            etype = str(row.get("event_type", "")).strip()
            if not pid or not etype:
                continue
            latest_map[(pid, etype)] = row.to_dict()
    now_dt = datetime.now()
    items: list[dict] = []
    profile_rules: list[dict] = []

    for pid in project_ids:
        profile = _resolve_workflow_profile_for_project(pid, APP_CONFIG)
        p_rules = profile.get("process_thresholds", {})
        notice_min_days = max(1, int(_safe_float(p_rules.get("notice_min_days", base_notice_min_days), base_notice_min_days)))
        feedback_max_days = max(1, int(_safe_float(p_rules.get("feedback_max_days", base_feedback_max_days), base_feedback_max_days)))
        profile_rules.append(
            {
                "project_id": pid,
                "profile_id": profile.get("profile_id", "research_competition"),
                "profile_label": profile.get("profile_label", FUND_PROFILE_LABELS.get("research_competition", "research/competition")),
                "notice_min_days": notice_min_days,
                "feedback_max_days": feedback_max_days,
            }
        )
        notice = latest_map.get((pid, "notice_sent"), {})
        audit_start = latest_map.get((pid, "audit_start"), {})
        opinion_req = latest_map.get((pid, "opinion_requested"), {})
        opinion_recv = latest_map.get((pid, "opinion_received"), {})

        notice_dt = _parse_dt_flexible(notice.get("event_time", ""))
        audit_start_dt = _parse_dt_flexible(audit_start.get("event_time", ""))
        req_dt = _parse_dt_flexible(opinion_req.get("event_time", ""))
        recv_dt = _parse_dt_flexible(opinion_recv.get("event_time", ""))

        notice_deadline = _add_business_days(audit_start_dt, -notice_min_days) if audit_start_dt else None
        if audit_start_dt is None:
            status = "unknown"
            detail = "\u7f3a\u5c11\u5ba1\u8ba1\u5b9e\u65bd\u5f00\u59cb\u4e8b\u4ef6"
        elif notice_dt is None:
            if now_dt >= audit_start_dt:
                status = "overdue"
                detail = f"\u7f3a\u5c11\u5ba1\u8ba1\u901a\u77e5\u4e8b\u4ef6\uff1a\u9700\u81f3\u5c11\u63d0\u524d {notice_min_days} \u4e2a\u5de5\u4f5c\u65e5"
            else:
                remain = _business_days_between(now_dt, audit_start_dt)
                status = "warn" if remain < notice_min_days else "ok"
                detail = f"\u5c1a\u672a\u8bb0\u5f55\u5ba1\u8ba1\u901a\u77e5\uff0c\u8ddd\u79bb\u5ba1\u8ba1\u5f00\u59cb\u7ea6 {remain} \u4e2a\u5de5\u4f5c\u65e5"
        else:
            lead_days = _business_days_between(notice_dt, audit_start_dt)
            if lead_days < notice_min_days:
                status = "overdue"
                detail = f"\u901a\u77e5\u63d0\u524d\u5929\u6570\u4e0d\u8db3\uff1a{lead_days} < {notice_min_days}"
            else:
                status = "ok"
                detail = f"\u901a\u77e5\u63d0\u524d\u5929\u6570 {lead_days}\uff0c\u7b26\u5408\u8981\u6c42"

        items.append(
            {
                "project_id": pid,
                "rule_id": "PROC_NOTICE_3WD",
                "rule_name": "\u5ba1\u8ba1\u901a\u77e5\u63d0\u524d\u9001\u8fbe",
                "status": status,
                "status_label": SLA_STATUS_LABELS.get(status, status),
                "detail": detail,
                "deadline": notice_deadline.strftime("%Y-%m-%d %H:%M:%S") if notice_deadline else "",
                "event_base_time": audit_start_dt.strftime("%Y-%m-%d %H:%M:%S") if audit_start_dt else "",
                "required_days": notice_min_days,
                "workflow_profile": profile.get("profile_id", "research_competition"),
                "workflow_profile_label": profile.get("profile_label", FUND_PROFILE_LABELS.get("research_competition", "research/competition")),
            }
        )

        feedback_deadline = _add_business_days(req_dt, feedback_max_days) if req_dt else None
        if req_dt is None:
            status = "unknown"
            detail = "\u7f3a\u5c11\u5f81\u6c42\u610f\u89c1\u7a3f\u53d1\u9001\u4e8b\u4ef6"
        elif recv_dt is None:
            elapsed = _business_days_between(req_dt, now_dt)
            if elapsed > feedback_max_days:
                status = "overdue"
                detail = f"\u53cd\u9988\u5df2\u8d85\u671f\uff1a{elapsed} > {feedback_max_days} \u4e2a\u5de5\u4f5c\u65e5"
            elif elapsed >= max(feedback_max_days - 2, 1):
                status = "warn"
                detail = f"\u53cd\u9988\u4e34\u8fd1\u65f6\u9650\uff1a\u5df2\u7528 {elapsed} \u4e2a\u5de5\u4f5c\u65e5"
            else:
                status = "ok"
                detail = f"\u53cd\u9988\u4ecd\u5728\u65f6\u9650\u5185\uff1a\u5df2\u7528 {elapsed} \u4e2a\u5de5\u4f5c\u65e5"
        else:
            elapsed = _business_days_between(req_dt, recv_dt)
            if elapsed > feedback_max_days:
                status = "overdue"
                detail = f"\u53cd\u9988\u65f6\u9650\u8d85\u6807\uff1a{elapsed} > {feedback_max_days} \u4e2a\u5de5\u4f5c\u65e5"
            else:
                status = "ok"
                detail = f"\u53cd\u9988\u5df2\u5b8c\u6210\uff0c\u8017\u65f6 {elapsed} \u4e2a\u5de5\u4f5c\u65e5"

        items.append(
            {
                "project_id": pid,
                "rule_id": "PROC_FEEDBACK_10WD",
                "rule_name": "\u5f81\u6c42\u610f\u89c1\u53cd\u9988\u65f6\u9650",
                "status": status,
                "status_label": SLA_STATUS_LABELS.get(status, status),
                "detail": detail,
                "deadline": feedback_deadline.strftime("%Y-%m-%d %H:%M:%S") if feedback_deadline else "",
                "event_base_time": req_dt.strftime("%Y-%m-%d %H:%M:%S") if req_dt else "",
                "required_days": feedback_max_days,
                "workflow_profile": profile.get("profile_id", "research_competition"),
                "workflow_profile_label": profile.get("profile_label", FUND_PROFILE_LABELS.get("research_competition", "research/competition")),
            }
        )

        evidence_check = _workflow_evidence_check(pid, profile)
        coverage_score = round(_safe_float(evidence_check.get("overall_coverage_score", 100), 100), 2)
        missing_total = int(_safe_float(evidence_check.get("missing_total", 0), 0))
        expense_count = int(_safe_float(evidence_check.get("expense_count", 0), 0))
        voucher_req = profile.get("required_voucher_types", []) if isinstance(profile.get("required_voucher_types", []), list) else []
        multimodal_req = profile.get("required_multimodal_types", []) if isinstance(profile.get("required_multimodal_types", []), list) else []
        required_total = len(voucher_req) + len(multimodal_req)
        ev_raw_status = str(evidence_check.get("status", "ok")).strip().lower()
        if ev_raw_status == "critical":
            ev_status = "overdue"
        elif ev_raw_status in ("ok", "warn"):
            ev_status = ev_raw_status
        else:
            ev_status = "unknown"

        if required_total <= 0:
            ev_status = "ok"
            ev_detail = "\u5f53\u524d\u6d41\u7a0b\u672a\u914d\u7f6e\u5f3a\u5236\u8bc1\u636e\u8981\u6c42"
        elif expense_count <= 0:
            ev_status = "ok"
            ev_detail = "\u5f53\u524d\u65e0\u652f\u51fa\u8bb0\u5f55\uff0c\u6682\u4e0d\u89e6\u53d1\u8986\u76d6\u68c0\u67e5"
        elif ev_status == "overdue":
            ev_detail = f"\u8bc1\u636e\u8986\u76d6\u7387\u8f83\u4f4e\uff1a{coverage_score:.1f}%\uff08\u7f3a\u5931 {missing_total} \u6761\u652f\u51fa\u5173\u8054\uff09"
        elif ev_status == "warn":
            ev_detail = f"\u8bc1\u636e\u8986\u76d6\u9884\u8b66\uff1a{coverage_score:.1f}%\uff08\u7f3a\u5931 {missing_total} \u6761\u652f\u51fa\u5173\u8054\uff09"
        elif ev_status == "ok":
            ev_detail = f"\u8bc1\u636e\u8986\u76d6\u826f\u597d\uff1a{coverage_score:.1f}%"
        else:
            ev_detail = "\u8bc1\u636e\u8986\u76d6\u72b6\u6001\u672a\u77e5"

        items.append(
            {
                "project_id": pid,
                "rule_id": "PROC_EVIDENCE_COVERAGE",
                "rule_name": "\u8bc1\u636e\u8986\u76d6\u5b8c\u6574\u6027",
                "status": ev_status,
                "status_label": SLA_STATUS_LABELS.get(ev_status, ev_status),
                "detail": ev_detail,
                "deadline": "",
                "event_base_time": "",
                "required_days": 0,
                "workflow_profile": profile.get("profile_id", "research_competition"),
                "workflow_profile_label": profile.get("profile_label", FUND_PROFILE_LABELS.get("research_competition", "research/competition")),
                "coverage_score": coverage_score,
                "missing_total": missing_total,
                "expense_count": expense_count,
                "required_total": required_total,
                "evidence_status_raw": ev_raw_status,
            }
        )

    for item in items:
        score = _priority_score_from_item(item)
        level = _priority_level_from_score(score)
        item["priority_score"] = score
        item["priority"] = level
        item["priority_label"] = PRIORITY_LABELS.get(level, level)

    items.sort(
        key=lambda x: (
            -int(_safe_float(x.get("priority_score", 0), 0)),
            str(x.get("project_id", "")),
            str(x.get("rule_id", "")),
        )
    )

    summary = {
        "projects": len(project_ids),
        "checks": len(items),
        "overdue": sum(1 for x in items if x.get("status") == "overdue"),
        "warn": sum(1 for x in items if x.get("status") == "warn"),
        "ok": sum(1 for x in items if x.get("status") == "ok"),
        "unknown": sum(1 for x in items if x.get("status") == "unknown"),
    }

    tasks = {"created": 0, "skipped": 0, "cases": [], "skipped_rows": [], "by_priority": {"high": 0, "normal": 0, "low": 0}}
    if create_tasks:
        task_candidates = [
            x
            for x in items
            if x.get("status") == "overdue"
            or (x.get("rule_id") == "PROC_EVIDENCE_COVERAGE" and x.get("status") == "warn")
        ]
        if task_candidates:
            conn = connect(DB_PATH)
            for item in task_candidates:
                pid = str(item.get("project_id", "")).strip()
                rule_id = str(item.get("rule_id", "")).strip()
                marker = f"PROCESS::{rule_id}"
                existing = conn.execute(
                    "SELECT case_id FROM audit_case WHERE project_id = ? AND expense_id = ? AND status != 'closed' ORDER BY created_at DESC LIMIT 1",
                    (pid, marker),
                ).fetchone()
                if existing:
                    tasks["skipped_rows"].append(
                        {
                            "project_id": pid,
                            "rule_id": rule_id,
                            "priority": item.get("priority", "normal"),
                            "priority_score": int(_safe_float(item.get("priority_score", 0), 0)),
                            "reason": f"existing open case {existing[0]}",
                        }
                    )
                    continue

                case_id = "CASEP" + datetime.now().strftime("%Y%m%d%H%M%S%f")
                if rule_id == "PROC_EVIDENCE_COVERAGE":
                    summary_text = f"\u8bc1\u636e\u8986\u76d6\u4e0d\u8db3\uff1a{item.get('rule_name', rule_id)}"
                else:
                    summary_text = f"\u6d41\u7a0b\u65f6\u9650\u8d85\u671f\uff1a{item.get('rule_name', rule_id)}"
                sla_due = calc_sla_due("rectification", APP_CONFIG, project_id=pid)
                priority_score = int(_safe_float(item.get("priority_score", _priority_score_from_item(item)), 0))
                priority = str(item.get("priority", _priority_level_from_score(priority_score))).strip().lower()
                if priority not in PRIORITY_LABELS:
                    priority = _priority_level_from_score(priority_score)
                create_case(
                    conn,
                    case_id,
                    pid,
                    marker,
                    summary_text[:200],
                    owner_role="auditor",
                    status="in_review",
                    stage="rectification",
                    assignee_role="owner",
                    assignee_id="",
                    sla_due=sla_due,
                    priority=priority,
                )
                add_log(
                    conn,
                    "LOG" + datetime.now().strftime("%Y%m%d%H%M%S%f"),
                    case_id,
                    "process_deadline_auto_task",
                    str(item.get("detail", ""))[:400],
                    actor_role,
                )
                tasks["by_priority"][priority] = tasks["by_priority"].get(priority, 0) + 1
                tasks["cases"].append(
                    {
                        "case_id": case_id,
                        "project_id": pid,
                        "rule_id": rule_id,
                        "summary": summary_text,
                        "sla_due": sla_due,
                        "priority": priority,
                        "priority_label": PRIORITY_LABELS.get(priority, priority),
                        "priority_score": priority_score,
                    }
                )
            conn.close()

    tasks["created"] = len(tasks["cases"])
    tasks["skipped"] = len(tasks["skipped_rows"])
    if tasks["created"] > 0:
        _export_tables_to_csv(_output_data_dir_abs(), tables=["audit_case", "audit_log"])

    return {
        "rules": {"notice_min_days": base_notice_min_days, "feedback_max_days": base_feedback_max_days, "profiles": profile_rules},
        "summary": summary,
        "items": items,
        "tasks": tasks,
    }


def _normalize_rule_library(payload: dict | None) -> dict:
    base = _default_rule_library()
    data = payload if isinstance(payload, dict) else {}
    version = str(data.get("version") or base["version"]).strip() or base["version"]
    rules = data.get("rules")
    if not isinstance(rules, list):
        rules = base["rules"]
    normalized_rules = []
    for idx, rule in enumerate(rules):
        if not isinstance(rule, dict):
            continue
        rid = str(rule.get("rule_id") or f"R_CUSTOM_{idx+1:03d}").strip()
        name = str(rule.get("name") or rid).strip()
        severity = str(rule.get("severity") or "medium").lower()
        if severity not in RULE_SEVERITY_SCORE:
            severity = "medium"
        normalized_rules.append(
            {
                "rule_id": rid,
                "name": name,
                "enabled": bool(rule.get("enabled", True)),
                "severity": severity,
                "keywords": [str(k).strip() for k in (rule.get("keywords") or []) if str(k).strip()],
                "steps": [str(s).strip() for s in (rule.get("steps") or []) if str(s).strip()],
                "risk_points": [str(s).strip() for s in (rule.get("risk_points") or []) if str(s).strip()],
                "evidence": [str(s).strip() for s in (rule.get("evidence") or []) if str(s).strip()],
                "suggestion": str(rule.get("suggestion") or "").strip(),
            }
        )
    if not normalized_rules:
        normalized_rules = base["rules"]
    return {
        "version": version,
        "updated_at": str(data.get("updated_at") or _now()),
        "updated_by": str(data.get("updated_by") or "system"),
        "rules": normalized_rules,
    }


def _load_rule_library() -> dict:
    if not os.path.exists(RULE_LIBRARY_PATH):
        library = _default_rule_library()
        _save_rule_library(library)
        return library
    try:
        with open(RULE_LIBRARY_PATH, "r", encoding="utf-8") as f:
            payload = yaml.safe_load(f) or {}
        return _normalize_rule_library(payload)
    except Exception:
        library = _default_rule_library()
        _save_rule_library(library)
        return library


def _save_rule_library(library: dict) -> dict:
    normalized = _normalize_rule_library(library)
    with open(RULE_LIBRARY_PATH, "w", encoding="utf-8") as f:
        yaml.safe_dump(normalized, f, allow_unicode=True, sort_keys=False)

    conn = connect(DB_PATH)
    upsert_table(
        conn,
        "rule_library_meta",
        pd.DataFrame(
            [
                {
                    "meta_id": "default",
                    "version": normalized.get("version", "v1.0.0"),
                    "is_active": 1,
                    "updated_at": normalized.get("updated_at", _now()),
                    "updated_by": normalized.get("updated_by", "system"),
                    "note": "",
                }
            ]
        ),
        key_cols=["meta_id"],
    )
    conn.commit()
    conn.close()
    return normalized


def _extract_keywords(text: str, top_n: int = 8) -> list[str]:
    raw = re.split(r"[锛屻€傦紱锛氥€?.;:\s/\\|()\[\]{}<>\"'`~!@#$%^&*+=?-]+", str(text or "").lower())
    stop = {"", "the", "and", "or", "with", "from", "this", "that", "for", "to", "of", "a", "an", "is", "are", "on"}
    kept = []
    for token in raw:
        if len(token) <= 1 or token in stop:
            continue
        kept.append(token)
    freq = {}
    for token in kept:
        freq[token] = freq.get(token, 0) + 1
    ranked = sorted(freq.items(), key=lambda kv: (-kv[1], -len(kv[0]), kv[0]))
    return [k for k, _ in ranked[:top_n]]


def _evaluate_rule_library(question: str, context: str, library: dict) -> tuple[dict, list[dict]]:
    text = f"{question}\n{context}".lower()
    hit_rules = []
    for rule in library.get("rules", []):
        if not rule.get("enabled", True):
            continue
        keywords = [str(k).strip().lower() for k in (rule.get("keywords") or []) if str(k).strip()]
        matched = [kw for kw in keywords if kw and kw in text]
        fields = [str(f).strip() for f in (rule.get("fields") or rule.get("matched_fields") or []) if str(f).strip()]
        matched_fields = []
        if fields:
            for f in fields:
                low = f.lower()
                # accept both full "table.field" and bare field token in text for demo explainability
                bare = low.split(".")[-1]
                if (low and low in text) or (bare and bare in text):
                    matched_fields.append(f)
        if matched:
            hit_rules.append(
                {
                    "rule_id": rule.get("rule_id", ""),
                    "rule_name": rule.get("name", ""),
                    "severity": str(rule.get("severity", "medium")).lower(),
                    "matched_keywords": matched,
                    "matched_tokens": matched,
                    "matched_fields": matched_fields,
                    "steps": rule.get("steps", []),
                    "risk_points": rule.get("risk_points", []),
                    "evidence": rule.get("evidence", []),
                    "suggestion": rule.get("suggestion", ""),
                }
            )

    if not hit_rules:
        default_steps = [
            "定位问题对应预算与支出",
            "检查凭证与多模态证据完整性",
            "形成复核与整改闭环",
        ]
        result = {
            "problem": question,
            "summary": "未命中自定义规则，返回通用治理步骤。",
            "steps": default_steps,
            "risk_points": ["需人工复核"],
            "evidence": ["项目预算表", "支出明细", "凭证", "多模态证据"],
            "suggestion": "由审计员确认阈值后执行复核。",
            "rule_trace": {"library_version": library.get("version", "v1.0.0"), "enabled_rules": 0, "hit_rules": []},
        }
        return result, []

    def _unique_concat(field: str) -> list[str]:
        items = []
        seen = set()
        for hit in hit_rules:
            for val in (hit.get(field) or []):
                text_val = str(val).strip()
                if not text_val or text_val in seen:
                    continue
                seen.add(text_val)
                items.append(text_val)
        return items

    top = max(hit_rules, key=lambda x: RULE_SEVERITY_SCORE.get(x.get("severity", "medium"), 2))
    summary = f"命中 {len(hit_rules)} 条规则，最高风险级别为 {top.get('severity', 'medium')}。"
    result = {
        "problem": question,
        "summary": summary,
        "steps": _unique_concat("steps"),
        "risk_points": _unique_concat("risk_points"),
        "evidence": _unique_concat("evidence"),
        "suggestion": top.get("suggestion", ""),
        "rule_trace": {
            "library_version": library.get("version", "v1.0.0"),
            "enabled_rules": int(sum(1 for r in library.get("rules", []) if r.get("enabled", True))),
            "hit_rules": [
                {
                    "rule_id": hit.get("rule_id", ""),
                    "rule_name": hit.get("rule_name", ""),
                    "severity": hit.get("severity", "medium"),
                    "matched_keywords": hit.get("matched_keywords", []),
                }
                for hit in hit_rules
            ],
        },
    }
    return result, hit_rules


def _upsert_rule_meta(library: dict) -> None:
    conn = connect(DB_PATH)
    upsert_table(
        conn,
        "rule_library_meta",
        pd.DataFrame(
            [
                {
                    "meta_id": "default",
                    "version": library.get("version", "v1.0.0"),
                    "is_active": 1,
                    "updated_at": library.get("updated_at", _now()),
                    "updated_by": library.get("updated_by", "system"),
                    "note": "",
                }
            ]
        ),
        key_cols=["meta_id"],
    )
    conn.commit()
    conn.close()


def _mask_name(value: object) -> str:
    text = str(value or "").strip()
    if len(text) <= 1:
        return text or "--"
    if len(text) == 2:
        return text[0] + "*"
    return text[0] + "*" * (len(text) - 2) + text[-1]


def _mask_pii_text(value: object) -> str:
    text = str(value or "")
    if not text:
        return ""

    # Mainland mobile numbers, email and ID card masking.
    text = re.sub(r"(?<!\d)(1\d{2})\d{4}(\d{4})(?!\d)", r"\1****\2", text)
    text = re.sub(r"\b([A-Za-z0-9._%+-]{1,2})[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b", r"\1***@\2", text)
    text = re.sub(r"\b(\d{6})\d{8}(\d{4}[\dXx]?)\b", r"\1********\2", text)
    return text


def _anonymize_identifier(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return "anon_" + hash_text(text)[:10]


def _try_parse_json(raw: object) -> object:
    text = str(raw or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except Exception:
        return {}


def _to_json_text(value: object) -> str:
    try:
        return json.dumps(value if value is not None else {}, ensure_ascii=False)
    except Exception:
        return "{}"


def _create_rule_review_task(
    *,
    question: str,
    context: str,
    project_id: str,
    expense_id: str,
    result: dict,
    created_role: str,
    created_by: str,
    model: str,
    library_version: str,
) -> dict:
    review_id = "RV" + datetime.now().strftime("%Y%m%d%H%M%S%f")
    masked_question = _mask_pii_text(question)
    row = {
        "review_id": review_id,
        "project_id": project_id,
        "expense_id": expense_id,
        "question": question[:2000],
        "question_masked": masked_question[:2000],
        "context": _mask_pii_text(context)[:4000],
        "ai_result_json": _to_json_text(result)[:12000],
        "final_result_json": "",
        "review_status": "pending",
        "review_decision": "",
        "review_note": "",
        "created_by": _anonymize_identifier(created_by),
        "created_role": created_role,
        "reviewer_id": "",
        "reviewer_role": "",
        "model": str(model or ""),
        "library_version": str(library_version or "v1.0.0"),
        "legal_basis": PIPL_LEGAL_BASIS,
        "pii_masked": 1,
        "created_at": _now(),
        "reviewed_at": "",
    }
    conn = connect(DB_PATH)
    upsert_table(conn, "rule_review_task", pd.DataFrame([row]), key_cols=["review_id"])
    conn.commit()
    conn.close()
    return row


def _review_row_to_response(row: dict, role_val: str) -> dict:
    item = dict(row)
    ai_result = _try_parse_json(item.get("ai_result_json"))
    final_result = _try_parse_json(item.get("final_result_json"))
    item["ai_result"] = ai_result
    item["final_result"] = final_result
    if role_val != "auditor":
        item["question"] = item.get("question_masked") or _mask_pii_text(item.get("question", ""))
        item["review_note"] = _mask_pii_text(item.get("review_note", ""))
        item["created_by"] = _anonymize_identifier(item.get("created_by", ""))
        item["reviewer_id"] = _anonymize_identifier(item.get("reviewer_id", ""))
    return item


def _security_cfg() -> dict:
    cfg = APP_CONFIG.get("security", {})
    if not isinstance(cfg, dict):
        cfg = {}
    auth_required = bool(cfg.get("auth_required", False))
    allow_header_role_fallback = bool(cfg.get("allow_header_role_fallback", True))
    token_rows = cfg.get("demo_tokens", [])
    token_map: dict[str, dict] = {}
    if isinstance(token_rows, list):
        for row in token_rows:
            if not isinstance(row, dict):
                continue
            key = str(row.get("key", "")).strip()
            if not key:
                continue
            role_val = ROLE_ALIASES.get(str(row.get("role", ROLE_DEFAULT)).strip().lower(), str(row.get("role", ROLE_DEFAULT)).strip().lower())
            if role_val not in ("auditor", "dean", "owner"):
                role_val = ROLE_DEFAULT
            scopes = row.get("scopes", [])
            if not isinstance(scopes, list):
                scopes = ["read"]
            token_map[key] = {
                "role": role_val,
                "user_id": str(row.get("user_id", "")).strip(),
                "dept_id": str(row.get("dept_id", "")).strip(),
                "scopes": [str(s).strip().lower() for s in scopes if str(s).strip()],
            }
    return {
        "auth_required": auth_required,
        "allow_header_role_fallback": allow_header_role_fallback,
        "token_map": token_map,
    }


def _resolve_identity(role: Optional[str], request: Optional[Request]) -> dict:
    sec = _security_cfg()
    api_key = ""
    if request is not None:
        api_key = ((request.headers.get("x-api-key") or "").strip() or (request.query_params.get("api_key", "") or "").strip())
    token_info = sec["token_map"].get(api_key) if api_key else None
    if token_info:
        return {
            "role": token_info["role"],
            "user_id": token_info["user_id"],
            "dept_id": token_info["dept_id"],
            "auth_mode": "api_key",
            "api_key_present": True,
            "api_key_valid": True,
        }

    header_role = (request.headers.get("x-role") if request else "") or ""
    if sec.get("auth_required") and not sec.get("allow_header_role_fallback"):
        header_role = ""

    role_val = (role or header_role or ROLE_DEFAULT).strip().lower()
    role_val = ROLE_ALIASES.get(role_val, role_val)
    if role_val not in ("auditor", "dean", "owner"):
        role_val = ROLE_DEFAULT
    user_id = ((request.headers.get("x-user-id") if request else "") or "").strip()
    dept_id = ((request.headers.get("x-dept-id") if request else "") or "").strip()
    return {
        "role": role_val,
        "user_id": user_id,
        "dept_id": dept_id,
        "auth_mode": "header",
        "api_key_present": bool(api_key),
        "api_key_valid": False,
    }


def _resolve_role(role: Optional[str], request: Optional[Request]) -> tuple[str, str, str]:
    identity = _resolve_identity(role, request)
    return identity["role"], identity["user_id"], identity["dept_id"]


def _required_roles_for_write(path: str, method: str) -> set[str]:
    admin_only = {
        "/api/data/import",
        "/api/sync/adapters/run",
        "/api/rules/app_config",
        "/api/rules/governance",
        "/api/rules/library",
        "/api/rules/library/toggle",
        "/api/ai/providers/switch",
    }
    if path in admin_only:
        return {"auditor"}
    if method == "DELETE" and path.startswith("/api/projects/"):
        return {"auditor"}
    # Demo usability: allow project owner to trigger analysis job (async) as well.
    # Keep the direct run endpoint restricted to higher roles.
    if path == "/api/analysis/jobs/start":
        return {"auditor", "dean", "owner"}
    if path == "/api/analysis/run":
        return {"auditor", "dean"}
    if path.startswith("/api/audit/"):
        return {"auditor", "dean"}
    return {"auditor", "dean", "owner"}


@app.middleware("http")
async def _security_middleware(request: Request, call_next):
    method = request.method.upper()
    path = request.url.path or ""
    if method in ("GET", "HEAD", "OPTIONS") or not path.startswith("/api/"):
        return await call_next(request)

    sec = _security_cfg()
    identity = _resolve_identity(None, request)
    if sec.get("auth_required", False) and identity.get("auth_mode") != "api_key":
        return JSONResponse(
            status_code=401,
            content={
                "detail": "Authentication required for write APIs. Provide x-api-key.",
                "hint": "Set security.auth_required=false for local demo mode.",
            },
        )

    allowed_roles = _required_roles_for_write(path, method)
    role_val = str(identity.get("role", ROLE_DEFAULT))
    if role_val not in allowed_roles:
        return JSONResponse(
            status_code=403,
            content={
                "detail": "Forbidden for current role",
                "role": role_val,
                "allowed_roles": sorted(list(allowed_roles)),
                "path": path,
            },
        )

    request.state.role = role_val
    request.state.user_id = str(identity.get("user_id", ""))
    request.state.dept_id = str(identity.get("dept_id", ""))
    request.state.auth_mode = str(identity.get("auth_mode", "header"))
    return await call_next(request)


def _filter_projects_for_role(df: pd.DataFrame, role: str, user_id: str, dept_id: str) -> pd.DataFrame:
    if df.empty:
        return df
    view = df.copy()
    if role == "owner" and user_id:
        view = view[view["leader_id"].astype(str) == user_id]
    elif role == "dean" and dept_id and "dept_id" in view.columns:
        view = view[view["dept_id"].astype(str) == dept_id]
    return view


def _mask_project_row(row: dict, role: str) -> dict:
    if role == "auditor":
        return row
    masked = dict(row)
    if "leader_id" in masked:
        masked["leader_id"] = _mask_name(masked.get("leader_id"))
    return masked


def _mask_expense_rows(rows: list[dict], role: str) -> list[dict]:
    if role == "auditor":
        return rows
    masked = []
    for row in rows:
        item = dict(row)
        if "payee" in item:
            item["payee"] = _mask_name(item.get("payee"))
        masked.append(item)
    return masked


def _record_action(
    actor_role: str,
    action: str,
    target_type: str,
    target_id: str,
    note: str = "",
    before_snapshot: dict | None = None,
    after_snapshot: dict | None = None,
) -> None:
    def _infer_project_id(conn) -> str:
        # Best-effort: make lifecycle events traceable on one page.
        try:
            if target_type == "project":
                return str(target_id or "").strip()
            if target_type == "expense" and target_id:
                row = conn.execute("SELECT project_id FROM expense_detail WHERE expense_id = ? LIMIT 1", (str(target_id),)).fetchone()
                if row and row[0]:
                    return str(row[0])
            if target_type == "rule_review_task" and target_id:
                row = conn.execute("SELECT project_id FROM rule_review_task WHERE review_id = ? LIMIT 1", (str(target_id),)).fetchone()
                if row and row[0]:
                    return str(row[0])
            if target_type == "audit_case" and target_id:
                row = conn.execute("SELECT project_id FROM audit_case WHERE case_id = ? LIMIT 1", (str(target_id),)).fetchone()
                if row and row[0]:
                    return str(row[0])
        except Exception:
            return ""
        # Snapshot fallbacks (common for import/sync/report payloads)
        for snap in (after_snapshot, before_snapshot):
            if isinstance(snap, dict) and snap.get("project_id"):
                return str(snap.get("project_id") or "").strip()
        return ""

    conn = connect(DB_PATH)
    project_id = _infer_project_id(conn)
    log_action(
        conn,
        actor_role=actor_role,
        action=action,
        project_id=project_id,
        target_type=target_type,
        target_id=target_id,
        note=note,
        before_snapshot=before_snapshot,
        after_snapshot=after_snapshot,
    )
    conn.commit()
    conn.close()


def _analysis_job_trim_locked() -> None:
    if len(ANALYSIS_JOBS) <= ANALYSIS_JOB_MAX:
        return
    ordered = sorted(
        ANALYSIS_JOBS.values(),
        key=lambda x: str(x.get("created_at", "")),
    )
    drop_count = max(0, len(ordered) - ANALYSIS_JOB_MAX)
    for item in ordered[:drop_count]:
        jid = str(item.get("job_id", ""))
        if jid:
            ANALYSIS_JOBS.pop(jid, None)


def _analysis_job_active_locked() -> Optional[dict]:
    for job in ANALYSIS_JOBS.values():
        if job.get("status") in ("queued", "running"):
            return dict(job)
    return None


def _analysis_job_update(job_id: str, **kwargs) -> dict:
    with ANALYSIS_JOBS_LOCK:
        row = ANALYSIS_JOBS.get(job_id, {})
        if not row:
            return {}
        row = dict(row)
        row.update(kwargs)
        ANALYSIS_JOBS[job_id] = row
        return dict(row)


def _analysis_job_worker(job_id: str, run_ai: bool, actor_role: str) -> None:
    _analysis_job_update(job_id, status="running", started_at=_now(), progress=5, message="analysis started")
    try:
        info = _sync_all_data(run_ai=run_ai)
        _analysis_job_update(
            job_id,
            status="succeeded",
            progress=100,
            message="analysis completed",
            result=info,
            finished_at=_now(),
        )
        _record_action(
            actor_role=actor_role,
            action="run_analysis_async",
            target_type="system",
            target_id=job_id,
            note=f"run_ai={run_ai}",
            after_snapshot=info,
        )
    except Exception as e:
        _analysis_job_update(
            job_id,
            status="failed",
            progress=100,
            message=str(e),
            error=str(e),
            finished_at=_now(),
        )


def _analysis_job_start(run_ai: bool, actor_role: str = "auditor", submitter: str = "") -> dict:
    with ANALYSIS_JOBS_LOCK:
        active = _analysis_job_active_locked()
        if active:
            return {"ok": False, "job": active, "message": "analysis job is already running"}

        now = _now()
        job_id = "AJ" + datetime.now().strftime("%Y%m%d%H%M%S%f") + uuid4().hex[:6]
        row = {
            "job_id": job_id,
            "status": "queued",
            "progress": 0,
            "message": "queued",
            "run_ai": bool(run_ai),
            "submitter": submitter,
            "actor_role": actor_role,
            "created_at": now,
            "started_at": "",
            "finished_at": "",
            "result": {},
            "error": "",
        }
        ANALYSIS_JOBS[job_id] = row
        _analysis_job_trim_locked()

    worker = threading.Thread(
        target=_analysis_job_worker,
        args=(job_id, bool(run_ai), actor_role),
        name=f"analysis-job-{job_id}",
        daemon=True,
    )
    worker.start()
    return {"ok": True, "job": dict(row)}


def _analysis_job_get(job_id: str) -> dict:
    with ANALYSIS_JOBS_LOCK:
        row = ANALYSIS_JOBS.get(job_id)
        return dict(row) if row else {}


def _analysis_job_list(limit: int = 20) -> list[dict]:
    limit = max(1, min(int(limit), 100))
    with ANALYSIS_JOBS_LOCK:
        rows = sorted(ANALYSIS_JOBS.values(), key=lambda x: str(x.get("created_at", "")), reverse=True)
        return [dict(x) for x in rows[:limit]]


def _parse_extracted_info(raw: object) -> dict:
    if isinstance(raw, dict):
        return raw
    text = str(raw or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except Exception:
        return {}


def _derive_structured_evidence(
    evidence_id: str,
    expense_id: str,
    project_id: str,
    evidence_type: str,
    extracted_info: object,
    confidence: float,
) -> dict:
    info = _parse_extracted_info(extracted_info)
    keywords = []
    transcript = ""
    scene_label = ""
    people_count = None
    if isinstance(info, dict):
        if isinstance(info.get("keywords"), list):
            keywords = [str(x).strip() for x in info.get("keywords", []) if str(x).strip()]
        transcript = str(info.get("transcript") or "")
        scene_label = str(info.get("scene") or info.get("scene_label") or "")
        people_count_raw = info.get("people_count")
        if isinstance(people_count_raw, (int, float)):
            people_count = int(people_count_raw)
    if not keywords:
        base_text = " ".join(
            [
                str(info.get("summary", "")) if isinstance(info, dict) else "",
                str(info.get("extracted_info", "")) if isinstance(info, dict) else "",
                transcript,
            ]
        )
        keywords = _extract_keywords(base_text)
    return {
        "structured_id": f"ES{datetime.now().strftime('%Y%m%d%H%M%S%f')}",
        "evidence_id": evidence_id,
        "expense_id": expense_id,
        "project_id": project_id,
        "evidence_type": evidence_type,
        "scene_label": scene_label,
        "people_count": people_count,
        "transcript": transcript,
        "keywords_json": json.dumps(keywords, ensure_ascii=False),
        "confidence": confidence,
        "source": "upload_parser",
        "created_at": _now(),
    }


def _map_value(val: object, mapping: dict) -> object:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return val
    text = str(val)
    return mapping.get(text, mapping.get(text.lower(), text))


def _normalize_code(value: object, mapping: dict) -> object:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return value
    text = str(value).strip()
    if text in mapping:
        return text
    reverse = {v: k for k, v in mapping.items()}
    return reverse.get(text, text)


def _localize_metrics(data: dict, mapping: dict) -> dict:
    if not isinstance(data, dict):
        return {}
    out = {}
    for key, val in data.items():
        label = mapping.get(key, key)
        out[label] = val
    return out


def _safe_float(val: object, default: float = 0.0) -> float:
    try:
        return float(val)
    except Exception:
        return default


def _upgrade_level(current: str, target: str) -> str:
    order = {"pass": 0, "yellow": 1, "red": 2}
    return target if order.get(target, 0) > order.get(current, 0) else current


def _safe_json_text(payload: object) -> str:
    try:
        return json.dumps(payload, ensure_ascii=False, sort_keys=True)
    except Exception:
        return json.dumps(str(payload or ""), ensure_ascii=False)


def _expense_project_id(conn, expense_id: str) -> str:
    row = conn.execute(
        "SELECT project_id FROM expense_detail WHERE expense_id = ? LIMIT 1",
        (expense_id,),
    ).fetchone()
    return str(row[0]) if row and row[0] else ""


def _aggregate_hash_for_expense(conn, expense_id: str) -> tuple[str, str]:
    voucher_rows = conn.execute(
        "SELECT file_hash FROM voucher WHERE expense_id = ? ORDER BY voucher_id",
        (expense_id,),
    ).fetchall()
    mm_rows = conn.execute(
        "SELECT feature_hash FROM multimodal_evidence WHERE expense_id = ? ORDER BY evidence_id",
        (expense_id,),
    ).fetchall()
    voucher_hashes = [str(r[0]) for r in voucher_rows if r and str(r[0]).strip()]
    mm_hashes = [str(r[0]) for r in mm_rows if r and str(r[0]).strip()]
    voucher_hash = hash_text("|".join(voucher_hashes)) if voucher_hashes else ""
    multimodal_hash = hash_text("|".join(mm_hashes)) if mm_hashes else ""
    return voucher_hash, multimodal_hash


def _append_chain_event(
    conn,
    expense_id: str,
    project_id: str,
    source: str,
    payload: object,
    actor_role: str = "system",
) -> dict:
    eid = str(expense_id or "").strip()
    if not eid:
        return {}
    pid = str(project_id or "").strip() or _expense_project_id(conn, eid)
    now_text = _now()
    payload_json = _safe_json_text(payload)
    payload_hash = hash_text(payload_json)
    voucher_hash, multimodal_hash = _aggregate_hash_for_expense(conn, eid)

    prev = conn.execute(
        """
        SELECT block_hash, block_height
        FROM audit_chain_event
        WHERE expense_id = ?
        ORDER BY block_height DESC, created_at DESC
        LIMIT 1
        """,
        (eid,),
    ).fetchone()
    prev_hash = str(prev[0]) if prev and prev[0] else ""
    prev_height = int(prev[1]) if prev and prev[1] not in (None, "") else 0
    block_height = prev_height + 1
    raw_block = "|".join(
        [
            eid,
            str(block_height),
            prev_hash,
            payload_hash,
            voucher_hash,
            multimodal_hash,
            now_text,
            str(source or "unknown"),
        ]
    )
    block_hash = hash_text(raw_block)
    chain_tx_id = "SIMTX_" + hash_text(block_hash + now_text)[:24]
    event_id = "CH" + datetime.now().strftime("%Y%m%d%H%M%S%f")
    row = {
        "event_id": event_id,
        "expense_id": eid,
        "project_id": pid,
        "source": str(source or "unknown"),
        "payload_json": payload_json,
        "payload_hash": payload_hash,
        "voucher_hash": voucher_hash,
        "multimodal_hash": multimodal_hash,
        "prev_block_hash": prev_hash,
        "block_hash": block_hash,
        "block_height": block_height,
        "chain_time": now_text,
        "chain_tx_id": chain_tx_id,
        "actor_role": str(actor_role or "system"),
        "created_at": now_text,
    }
    upsert_table(conn, "audit_chain_event", pd.DataFrame([row]), key_cols=["event_id"])

    proof_row = {
        "proof_id": f"AH::{eid}",
        "expense_id": eid,
        "voucher_hash": voucher_hash,
        "multimodal_hash": multimodal_hash,
        "chain_time": now_text,
        "chain_tx_id": chain_tx_id,
    }
    upsert_table(conn, "audit_hash", pd.DataFrame([proof_row]), key_cols=["proof_id"])
    return row


def _verify_chain_integrity(rows: list[dict]) -> tuple[bool, list[str]]:
    if not rows:
        return False, ["missing_chain_event"]
    ordered = sorted(rows, key=lambda x: int(_safe_float(x.get("block_height", 0))))
    issues: list[str] = []
    prev_hash = ""
    expected_height = 1
    for row in ordered:
        eid = str(row.get("expense_id", ""))
        height = int(_safe_float(row.get("block_height", 0)))
        payload_hash = str(row.get("payload_hash", ""))
        voucher_hash = str(row.get("voucher_hash", ""))
        multimodal_hash = str(row.get("multimodal_hash", ""))
        chain_time = str(row.get("chain_time", ""))
        source = str(row.get("source", "unknown"))
        row_prev = str(row.get("prev_block_hash", ""))
        row_hash = str(row.get("block_hash", ""))

        if height != expected_height:
            issues.append("block_height_gap")
        if row_prev != prev_hash:
            issues.append("prev_hash_mismatch")

        raw_block = "|".join(
            [
                eid,
                str(height),
                row_prev,
                payload_hash,
                voucher_hash,
                multimodal_hash,
                chain_time,
                source,
            ]
        )
        calc_hash = hash_text(raw_block)
        if calc_hash != row_hash:
            issues.append("block_hash_mismatch")

        prev_hash = row_hash
        expected_height = height + 1

    dedup_issues = sorted(set(issues))
    return len(dedup_issues) == 0, dedup_issues


def _build_chain_status_map(expense_ids: list[str]) -> dict[str, dict]:
    if not expense_ids:
        return {}
    placeholders = ",".join(["?"] * len(expense_ids))
    chain_df = query_df(
        DB_PATH,
        f"""
        SELECT expense_id, block_height, prev_block_hash, block_hash, payload_hash,
               voucher_hash, multimodal_hash, chain_time, chain_tx_id, source
        FROM audit_chain_event
        WHERE expense_id IN ({placeholders})
        ORDER BY block_height ASC, created_at ASC
        """,
        expense_ids,
    )
    if chain_df.empty:
        return {}

    out: dict[str, dict] = {}
    for eid, grp in chain_df.groupby("expense_id"):
        rows = grp.fillna("").to_dict(orient="records")
        ok, issues = _verify_chain_integrity(rows)
        last = rows[-1] if rows else {}
        out[str(eid)] = {
            "event_count": int(len(rows)),
            "integrity_ok": bool(ok),
            "issues": issues,
            "latest_chain_tx_id": str(last.get("chain_tx_id", "")),
            "latest_block_hash": str(last.get("block_hash", "")),
            "latest_chain_time": str(last.get("chain_time", "")),
        }
    return out


def _export_tables_to_csv(data_dir: str, tables: list[str] | None = None) -> None:
    ensure_dir(data_dir)
    targets = set(tables) if tables else set(CSV_EXPORT_MAP.keys())
    for table, fname in CSV_EXPORT_MAP.items():
        if table not in targets:
            continue
        df = query_df(DB_PATH, f"SELECT * FROM {table}")
        save_csv(df, os.path.join(data_dir, fname))


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _workflow_profiles_cfg(config: dict) -> dict:
    cfg = config.get("workflow_profiles", {}) if isinstance(config, dict) else {}
    return cfg if isinstance(cfg, dict) else {}


def _infer_profile_by_name(project_name: str, project_type: str, config: dict) -> str:
    name = str(project_name or "").strip().lower()
    ptype = str(project_type or "").strip().lower()

    wf_profiles = _workflow_profiles_cfg(config)
    profile_map = wf_profiles.get("profiles", {}) if isinstance(wf_profiles.get("profiles", {}), dict) else {}
    infer_cfg = wf_profiles.get("inference", {}) if isinstance(wf_profiles.get("inference", {}), dict) else {}

    # 1) Name-based profile keywords (most specific first by hit count, then keyword length).
    profile_keywords = infer_cfg.get("profile_keywords", {}) if isinstance(infer_cfg.get("profile_keywords", {}), dict) else {}
    best_profile = ""
    best_score = 0
    best_len = 0
    for pid, kws in profile_keywords.items():
        if pid not in profile_map:
            continue
        keywords = kws if isinstance(kws, list) else []
        score = 0
        max_len = 0
        for kw in keywords:
            token = str(kw or "").strip().lower()
            if not token:
                continue
            if token in name:
                score += 1
                if len(token) > max_len:
                    max_len = len(token)
        if score > best_score or (score == best_score and max_len > best_len):
            best_profile = str(pid)
            best_score = score
            best_len = max_len
    if best_profile:
        return best_profile

    # 2) Explicit project_type mapping.
    type_map = infer_cfg.get("project_type_profile_map", {}) if isinstance(infer_cfg.get("project_type_profile_map", {}), dict) else {}
    mapped = str(type_map.get(ptype, "")).strip()
    if mapped in profile_map:
        return mapped

    # 3) Backward-compatible coarse fallback.
    if ptype in ("research", "teaching", "innovation"):
        return "research_competition" if "research_competition" in profile_map else next(iter(profile_map), "research_competition")
    if ptype in ("infrastructure", "construction", "capital"):
        if "infrastructure_renovation" in profile_map:
            return "infrastructure_renovation"
        return "infrastructure" if "infrastructure" in profile_map else next(iter(profile_map), "research_competition")
    if ptype in ("operations", "admin", "daily"):
        if "operations_high_frequency" in profile_map:
            return "operations_high_frequency"
        return "operations" if "operations" in profile_map else next(iter(profile_map), "research_competition")

    default_profile = str(wf_profiles.get("default_profile", "research_competition") or "research_competition").strip()
    return default_profile


def _resolve_workflow_profile_for_project(project_id: str, config: dict) -> dict:
    wf_profiles = _workflow_profiles_cfg(config)
    profile_map = wf_profiles.get("profiles", {}) if isinstance(wf_profiles.get("profiles", {}), dict) else {}
    default_profile = str(wf_profiles.get("default_profile", "research_competition") or "research_competition").strip()

    project_name = ""
    project_type = ""
    try:
        proj = query_df(DB_PATH, "SELECT project_name, project_type FROM projects WHERE project_id = ? LIMIT 1", [project_id])
        if not proj.empty:
            project_name = str(proj.iloc[0].get("project_name", ""))
            project_type = str(proj.iloc[0].get("project_type", ""))
    except Exception:
        pass

    inferred = _infer_profile_by_name(project_name, project_type, config)
    profile_id = inferred if inferred in profile_map else default_profile
    profile = profile_map.get(profile_id, {}) if isinstance(profile_map.get(profile_id, {}), dict) else {}

    return {
        "profile_id": profile_id,
        "profile_label": str(profile.get("label", FUND_PROFILE_LABELS.get(profile_id, profile_id))).strip(),
        "stage_sla_days": profile.get("stage_sla_days", {}) if isinstance(profile.get("stage_sla_days", {}), dict) else {},
        "process_thresholds": profile.get("process_thresholds", {}) if isinstance(profile.get("process_thresholds", {}), dict) else {},
        "required_controls": [str(x).strip() for x in (profile.get("required_controls", []) or []) if str(x).strip()],
        "ai_focus": [str(x).strip() for x in (profile.get("ai_focus", []) or []) if str(x).strip()],
        "required_voucher_types": [str(x).strip() for x in (profile.get("required_voucher_types", []) or []) if str(x).strip()],
        "required_multimodal_types": [str(x).strip() for x in (profile.get("required_multimodal_types", []) or []) if str(x).strip()],
    }


def _build_project_workflow_plan(
    project_id: str,
    config: dict,
    profile_id: Optional[str] = None,
    project_type_override: Optional[str] = None,
    project_name_override: Optional[str] = None,
) -> dict:
    proj = query_df(
        DB_PATH,
        "SELECT project_id, project_name, project_type, status, risk_level FROM projects WHERE project_id = ? LIMIT 1",
        [project_id],
    )
    if proj.empty:
        return {"project_id": project_id, "exists": False}

    row = proj.iloc[0]

    wf_profiles = _workflow_profiles_cfg(config)
    profile_map = wf_profiles.get("profiles", {}) if isinstance(wf_profiles.get("profiles", {}), dict) else {}
    default_profile = str(wf_profiles.get("default_profile", "research_competition") or "research_competition").strip()

    project_name = str(project_name_override or "").strip() or str(row.get("project_name", ""))
    effective_project_type = str(project_type_override or "").strip() or str(row.get("project_type", ""))

    inferred = _infer_profile_by_name(project_name, effective_project_type, config)
    requested_profile = str(profile_id or "").strip()

    profile_source = "inferred"
    if requested_profile and requested_profile in profile_map:
        profile_key = requested_profile
        profile_source = "override_profile"
    else:
        profile_key = inferred if inferred in profile_map else default_profile

    profile = profile_map.get(profile_key, {}) if isinstance(profile_map.get(profile_key, {}), dict) else {}

    wf = config.get("workflow", {}) if isinstance(config.get("workflow", {}), dict) else {}
    stages = wf.get("stages", ["approval", "rectification", "closed"])
    if not isinstance(stages, list) or not stages:
        stages = ["approval", "rectification", "closed"]

    default_days = float(wf.get("default_sla_days", 3) or 3)
    stage_sla = wf.get("sla_days", {}) if isinstance(wf.get("sla_days", {}), dict) else {}
    merged_sla = dict(stage_sla)
    merged_sla.update(profile.get("stage_sla_days", {}) if isinstance(profile.get("stage_sla_days", {}), dict) else {})

    stage_plan = []
    for st in stages:
        days = _safe_float(merged_sla.get(st, default_days), default_days)
        stage_plan.append({"stage": st, "stage_label": STAGE_LABELS.get(st, st), "sla_days": round(days, 2)})

    base_notice, base_feedback = _resolve_process_deadline_thresholds(_load_policy_reference())
    p_rules = profile.get("process_thresholds", {}) if isinstance(profile.get("process_thresholds", {}), dict) else {}
    notice_days = max(1, int(_safe_float(p_rules.get("notice_min_days", base_notice), base_notice)))
    feedback_days = max(1, int(_safe_float(p_rules.get("feedback_max_days", base_feedback), base_feedback)))

    project_type_label = PROJECT_TYPE_LABELS.get(effective_project_type, effective_project_type)

    required_controls = [str(x).strip() for x in (profile.get("required_controls", []) or []) if str(x).strip()]
    ai_focus = [str(x).strip() for x in (profile.get("ai_focus", []) or []) if str(x).strip()]
    required_voucher_types = [str(x).strip() for x in (profile.get("required_voucher_types", []) or []) if str(x).strip()]
    required_multimodal_types = [str(x).strip() for x in (profile.get("required_multimodal_types", []) or []) if str(x).strip()]

    return {
        "project_id": str(row.get("project_id", "")),
        "project_name": project_name,
        "project_type": effective_project_type,
        "project_type_label": project_type_label,
        "risk_level": str(row.get("risk_level", "")),
        "risk_level_label": RISK_LEVEL_LABELS.get(str(row.get("risk_level", "")), str(row.get("risk_level", ""))),
        "profile_id": profile_key,
        "profile_label": str(profile.get("label", FUND_PROFILE_LABELS.get(profile_key, profile_key))).strip(),
        "profile_source": profile_source,
        "stage_plan": stage_plan,
        "process_thresholds": {
            "notice_min_days": notice_days,
            "feedback_max_days": feedback_days,
        },
        "required_controls": required_controls,
        "ai_focus": ai_focus,
        "required_voucher_types": required_voucher_types,
        "required_multimodal_types": required_multimodal_types,
        "evidence_requirements": {
            "voucher_types": required_voucher_types,
            "multimodal_types": required_multimodal_types,
        },
        "exists": True,
    }


def _workflow_evidence_check(project_id: str, workflow_plan: dict) -> dict:
    required_voucher_types = [str(x).strip().lower() for x in (workflow_plan.get("required_voucher_types", []) or []) if str(x).strip()]
    required_multimodal_types = [str(x).strip().lower() for x in (workflow_plan.get("required_multimodal_types", []) or []) if str(x).strip()]

    exp_df = query_df(DB_PATH, "SELECT expense_id FROM expense_detail WHERE project_id = ?", [project_id])
    expense_ids = [str(x).strip() for x in exp_df.get("expense_id", pd.Series(dtype=str)).tolist() if str(x).strip()]
    expense_set = set(expense_ids)
    total_expense = len(expense_set)

    if total_expense == 0:
        return {
            "project_id": project_id,
            "profile_id": workflow_plan.get("profile_id", ""),
            "expense_count": 0,
            "voucher_requirements": [],
            "multimodal_requirements": [],
            "overall_coverage_score": 100.0,
            "status": "ok",
            "missing_total": 0,
            "missing_sample": [],
        }

    placeholders = ",".join(["?"] * total_expense)
    voucher_df = query_df(
        DB_PATH,
        f"SELECT expense_id, voucher_type FROM voucher WHERE expense_id IN ({placeholders})",
        expense_ids,
    )
    mm_df = query_df(
        DB_PATH,
        f"SELECT expense_id, evidence_type FROM multimodal_evidence WHERE expense_id IN ({placeholders})",
        expense_ids,
    )

    if not voucher_df.empty:
        voucher_df["voucher_type_norm"] = voucher_df["voucher_type"].astype(str).str.strip().str.lower()
        voucher_df["expense_id_norm"] = voucher_df["expense_id"].astype(str).str.strip()
    if not mm_df.empty:
        mm_df["evidence_type_norm"] = mm_df["evidence_type"].astype(str).str.strip().str.lower()
        mm_df["expense_id_norm"] = mm_df["expense_id"].astype(str).str.strip()

    coverage_values = []
    missing_all = set()

    voucher_items = []
    for vt in required_voucher_types:
        if voucher_df.empty:
            covered = set()
        else:
            covered = set(voucher_df[voucher_df["voucher_type_norm"] == vt]["expense_id_norm"].tolist())
        missing = sorted(list(expense_set - covered))
        missing_all.update(missing)
        coverage = len(covered) / max(total_expense, 1)
        coverage_values.append(coverage)
        voucher_items.append(
            {
                "type": vt,
                "covered": len(covered),
                "total": total_expense,
                "coverage_rate": round(coverage, 4),
                "ok": coverage >= 0.9,
                "missing_count": len(missing),
                "missing_sample": missing[:10],
            }
        )

    multimodal_items = []
    for mt in required_multimodal_types:
        if mm_df.empty:
            covered = set()
        else:
            covered = set(mm_df[mm_df["evidence_type_norm"] == mt]["expense_id_norm"].tolist())
        missing = sorted(list(expense_set - covered))
        missing_all.update(missing)
        coverage = len(covered) / max(total_expense, 1)
        coverage_values.append(coverage)
        multimodal_items.append(
            {
                "type": mt,
                "covered": len(covered),
                "total": total_expense,
                "coverage_rate": round(coverage, 4),
                "ok": coverage >= 0.8,
                "missing_count": len(missing),
                "missing_sample": missing[:10],
            }
        )

    if coverage_values:
        overall = sum(coverage_values) / len(coverage_values)
    else:
        overall = 1.0

    if overall >= 0.9:
        status = "ok"
    elif overall >= 0.7:
        status = "warn"
    else:
        status = "critical"

    return {
        "project_id": project_id,
        "profile_id": workflow_plan.get("profile_id", ""),
        "expense_count": total_expense,
        "voucher_requirements": voucher_items,
        "multimodal_requirements": multimodal_items,
        "overall_coverage_score": round(overall * 100, 2),
        "status": status,
        "missing_total": len(missing_all),
        "missing_sample": sorted(list(missing_all))[:20],
    }


def calc_sla_due(stage: str, config: dict, project_id: Optional[str] = None) -> str:
    wf = config.get("workflow", {})
    sla_days = wf.get("sla_days", {}) if isinstance(wf.get("sla_days", {}), dict) else {}
    default_days = float(wf.get("default_sla_days", 3))

    merged = dict(sla_days)
    if project_id:
        profile = _resolve_workflow_profile_for_project(str(project_id), config)
        merged.update(profile.get("stage_sla_days", {}))

    days = float(merged.get(stage, default_days))
    due = datetime.now() + timedelta(days=days)
    return due.strftime("%Y-%m-%d %H:%M:%S")


def sla_status(sla_due: str, status: str) -> str:
    if not sla_due or status == "closed":
        return "ok"
    try:
        due = datetime.strptime(sla_due, "%Y-%m-%d %H:%M:%S")
    except Exception:
        return "unknown"
    return "overdue" if datetime.now() > due else "ok"


def _deep_merge(base: dict, patch: dict) -> dict:
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key] = _deep_merge(base.get(key, {}), value)
        else:
            base[key] = value
    return base


def _read_upload_csv(upload: UploadFile) -> pd.DataFrame:
    content = upload.file.read()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return pd.read_csv(io.BytesIO(content), encoding=enc)
        except pd.errors.EmptyDataError:
            return pd.DataFrame()
        except UnicodeDecodeError:
            continue
        except Exception:
            break
    return pd.read_csv(io.BytesIO(content), encoding="utf-8", encoding_errors="ignore")


def _missing_ratio(expense_ids: list, ref_df: pd.DataFrame, ref_col: str) -> float:
    if not expense_ids:
        return 0.0
    if ref_df.empty or ref_col not in ref_df.columns:
        return 1.0
    present = set(ref_df[ref_col].dropna().tolist())
    missing = set(expense_ids) - present
    return len(missing) / max(len(expense_ids), 1)


def _latest_governance_snapshot(db_path: str) -> pd.DataFrame:
    gov_df = query_df(
        db_path,
        "SELECT table_name, quality_score, issues_json, created_at FROM data_governance ORDER BY created_at DESC",
    )
    if gov_df.empty:
        return gov_df
    return gov_df.sort_values("created_at").groupby("table_name").tail(1)


def _rule_severity(rule_result: dict) -> str:
    if not isinstance(rule_result, dict) or not rule_result:
        return "unknown"
    text = json.dumps(rule_result, ensure_ascii=False)
    high_keys = ["驳回", "严重", "重大", "高风险", "禁止", "违规", "red", "high"]
    mid_keys = ["复核", "整改", "异常", "不一致", "超支", "缺失", "预警", "yellow", "medium"]
    if any(k in text for k in high_keys):
        return "high"
    if any(k in text for k in mid_keys):
        return "medium"
    return "low"


def _resolve_governance_decision(
    pid: str,
    project_row: pd.Series,
    risk_level: str,
    anomaly_score: float,
    performance_score: float,
    rule_result: dict | None,
    db_path: str,
    config: dict,
) -> dict:
    cfg = config.get("governance_fusion", {})
    thresholds = cfg.get("thresholds", {})
    quality_min = float(thresholds.get("quality_min", 70))
    anomaly_high = float(thresholds.get("anomaly_high", 70))
    anomaly_mid = float(thresholds.get("anomaly_mid", 50))
    missing_high = float(thresholds.get("missing_high", 0.3))
    missing_mid = float(thresholds.get("missing_mid", 0.15))
    precedence = cfg.get("precedence", ["娌荤悊瑙勫垯", "瑙勫垯寮曟搸", "AI鍒嗘瀽"])

    exp_df = query_df(db_path, "SELECT expense_id, project_id, cost_category FROM expense_detail WHERE project_id = ?", [pid])
    exp_ids = exp_df["expense_id"].tolist() if not exp_df.empty else []
    voucher_df = query_df(db_path, "SELECT expense_id FROM voucher") if exp_ids else pd.DataFrame()
    mm_df = query_df(db_path, "SELECT expense_id, evidence_type FROM multimodal_evidence") if exp_ids else pd.DataFrame()
    miss_voucher = _missing_ratio(exp_ids, voucher_df, "expense_id")
    miss_mm = _missing_ratio(exp_ids, mm_df, "expense_id")

    exec_df = query_df(db_path, "SELECT project_id, status FROM execution_rate WHERE project_id = ?", [pid])
    exec_warn = int((exec_df["status"] == "warning").sum()) if not exec_df.empty else 0

    gov_latest = _latest_governance_snapshot(db_path)
    gov_tables = ["projects", "budget_total", "budget_item", "expense_detail", "voucher", "multimodal_evidence"]
    gov_flags = []
    min_quality = 100.0
    if not gov_latest.empty:
        for t in gov_tables:
            row = gov_latest[gov_latest["table_name"] == t]
            if row.empty:
                continue
            score = float(row.iloc[0].get("quality_score", 100.0))
            min_quality = min(min_quality, score)
            issues = []
            issues_json = row.iloc[0].get("issues_json", "") or ""
            try:
                issues = json.loads(issues_json).get("issues", [])
            except Exception:
                issues = []
            gov_flags.append(
                {"table": TABLE_LABELS.get(t, t), "score": score, "issues": len(issues)}
            )
    else:
        min_quality = 100.0

    rule_sev = _rule_severity(rule_result or {})
    score = 0
    if min_quality < quality_min:
        score += 2
    elif min_quality < quality_min + 10:
        score += 1
    if miss_voucher >= missing_high or miss_mm >= missing_high:
        score += 2
    elif miss_voucher >= missing_mid or miss_mm >= missing_mid:
        score += 1
    if anomaly_score >= anomaly_high:
        score += 2
    elif anomaly_score >= anomaly_mid:
        score += 1
    risk_norm = str(risk_level or "").strip().lower()
    if risk_norm in ("high", "高"):
        score += 2
    elif risk_norm in ("medium", "中"):
        score += 1
    if rule_sev == "high":
        score += 2
    elif rule_sev == "medium":
        score += 1
    if exec_warn > 0:
        score += 1

    if score >= 6:
        decision = "整改"
    elif score >= 4:
        decision = "复核"
    elif score >= 2:
        decision = "关注"
    else:
        decision = "通过"

    conflicts = []
    if anomaly_score < anomaly_mid and risk_norm in ("low", "auto", "低") and (rule_sev in ("high", "medium") or min_quality < quality_min):
        conflicts.append("AI风险较低，但治理规则/规则引擎提示异常")
    if anomaly_score >= anomaly_high and rule_sev == "low":
        conflicts.append("AI异常较高，但规则引擎未提示明显风险")
    if min_quality < quality_min and rule_sev == "low":
        conflicts.append("治理质量较低，但规则引擎未提示数据问题")

    evidence_rows = [
        {"source": "AI", "metric": "anomaly_score", "value": f"{anomaly_score:.1f}", "note": "越高风险越大"},
        {"source": "AI", "metric": "performance_score", "value": f"{performance_score:.1f}", "note": "越低风险越高"},
        {"source": "RuleEngine", "metric": "rule_severity", "value": rule_sev, "note": "规则库命中级别"},
        {"source": "Governance", "metric": "min_quality_score", "value": f"{min_quality:.1f}", "note": "数据治理最低质量分"},
        {"source": "Governance", "metric": "missing_voucher_ratio", "value": f"{miss_voucher:.0%}", "note": "缺失凭证比例"},
        {"source": "Governance", "metric": "missing_multimodal_ratio", "value": f"{miss_mm:.0%}", "note": "缺失多模态比例"},
        {"source": "Governance", "metric": "execution_warning_count", "value": str(exec_warn), "note": "执行率预警条数"},
    ]

    return {
        "decision": decision,
        "score": score,
        "precedence": " > ".join(precedence),
        "conflicts": conflicts,
        "evidence": evidence_rows,
        "gov_flags": gov_flags,
    }


def _compute_execution_rate(
    project_id: str,
    budget_items: list,
    expense_rows: list,
    config: dict,
    budget_total_val: float | None = None,
    start_date: str = "",
    end_date: str = "",
) -> list:
    def _stat_id(pid: str, category: str) -> str:
        # Stable deterministic key to avoid timestamp-based collisions.
        return f"ER::{pid}::{category}"

    def _parse_iso_date(value: object) -> datetime | None:
        txt = str(value or "").strip()
        if not txt:
            return None
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(txt[:19], fmt)
            except Exception:
                continue
        return None

    def _project_progress_ratio(s_date: str, e_date: str) -> float | None:
        s = _parse_iso_date(s_date)
        e = _parse_iso_date(e_date)
        if s is None or e is None or e <= s:
            return None
        total_days = (e - s).days
        if total_days <= 0:
            return None
        passed_days = (datetime.now() - s).days
        return max(0.0, min(1.0, passed_days / float(total_days)))

    risk_cfg = config.get("risk_thresholds", {})
    progress_cfg = risk_cfg.get("execution_progress", {})
    budget_dev_cfg = risk_cfg.get("budget_deviation", {})
    late_stage_ratio = float(progress_cfg.get("late_stage_ratio", 0.75))
    late_low_exec = float(progress_cfg.get("late_low_execution", 0.30))
    early_stage_ratio = float(progress_cfg.get("early_stage_ratio", 0.50))
    early_high_exec = float(progress_cfg.get("early_high_execution", 0.90))
    progress_dev_pp = float(progress_cfg.get("progress_deviation_pp", 0.20))
    dev_yellow = float(budget_dev_cfg.get("yellow_ratio", 0.15))
    dev_red = float(budget_dev_cfg.get("red_ratio", 0.30))
    equip_red = float(budget_dev_cfg.get("equipment_overrun_red_ratio", 0.10))
    progress_ratio = _project_progress_ratio(start_date, end_date)

    def _status_and_reason(rate: float, category: str, is_overall: bool = False) -> tuple[str, str]:
        if is_overall:
            norm_min, norm_max = config.get("execution_rate", {}).get("normal_range", {}).get("overall", [0.8, 1.1])
        else:
            norm_min, norm_max = config.get("execution_rate", {}).get("normal_range", {}).get("item", [0.7, 1.2])
        status = "normal" if norm_min <= rate <= norm_max else "warning"
        reasons: list[str] = []
        deviation = abs(rate - 1.0)
        if deviation >= dev_red:
            reasons.append("budget_deviation_red")
        elif deviation >= dev_yellow:
            reasons.append("budget_deviation_yellow")

        if str(category) == "equipment" and (rate - 1.0) >= equip_red:
            reasons.append("equipment_overrun_red")

        if is_overall and progress_ratio is not None:
            if progress_ratio >= late_stage_ratio and rate < late_low_exec:
                reasons.append("late_stage_lagging")
            if progress_ratio < early_stage_ratio and rate > early_high_exec:
                reasons.append("early_spending_spike")
            if abs(rate - progress_ratio) >= progress_dev_pp:
                reasons.append("progress_execution_gap")

        if reasons:
            status = "warning"
        anomaly_reason = ";".join(reasons)
        if not anomaly_reason and status == "warning":
            anomaly_reason = "check_multimodal"
        return status, anomaly_reason

    rows = []
    budget_items = budget_items or []
    expense_rows = expense_rows or []

    valid_expense_by_cat: dict[str, float] = {}
    for exp in expense_rows:
        if exp.get("status") != "valid":
            continue
        cat = str(exp.get("cost_category") or "manual")
        valid_expense_by_cat[cat] = valid_expense_by_cat.get(cat, 0.0) + _safe_float(exp.get("amount", 0))

    if not budget_items and budget_total_val is not None:
        total_valid = sum(valid_expense_by_cat.values())
        overall_rate = total_valid / budget_total_val if budget_total_val > 0 else 0
        status, anomaly_reason = _status_and_reason(overall_rate, "overall", is_overall=True)
        rows.append(
            {
                "stat_id": _stat_id(project_id, "overall"),
                "project_id": project_id,
                "cost_category": "overall",
                "period_type": "project",
                "period_start": "",
                "period_end": "",
                "budget_amount": round(float(budget_total_val), 2),
                "valid_expense": round(total_valid, 2),
                "execution_rate": round(overall_rate, 4),
                "status": status,
                "anomaly_reason": anomaly_reason,
            }
        )
        return rows

    budget_by_cat: dict[str, float] = {}
    for item in budget_items:
        cat = str(item.get("cost_category") or "manual")
        budget_by_cat[cat] = budget_by_cat.get(cat, 0.0) + _safe_float(item.get("approved_amount", 0))

    for cat in sorted(budget_by_cat.keys()):
        item_budget = budget_by_cat[cat]
        valid_exp = valid_expense_by_cat.get(cat, 0.0)
        rate = valid_exp / item_budget if item_budget > 0 else 0
        status, anomaly_reason = _status_and_reason(rate, cat, is_overall=False)
        rows.append(
            {
                "stat_id": _stat_id(project_id, cat),
                "project_id": project_id,
                "cost_category": cat,
                "period_type": "project",
                "period_start": "",
                "period_end": "",
                "budget_amount": round(item_budget, 2),
                "valid_expense": round(valid_exp, 2),
                "execution_rate": round(rate, 4),
                "status": status,
                "anomaly_reason": anomaly_reason,
            }
        )

    total_budget = sum(budget_by_cat.values())
    total_valid = sum(valid_expense_by_cat.values())
    overall_rate = total_valid / total_budget if total_budget > 0 else 0
    status, anomaly_reason = _status_and_reason(overall_rate, "overall", is_overall=True)
    rows.append(
        {
            "stat_id": _stat_id(project_id, "overall"),
            "project_id": project_id,
            "cost_category": "overall",
            "period_type": "project",
            "period_start": "",
            "period_end": "",
            "budget_amount": round(total_budget, 2),
            "valid_expense": round(total_valid, 2),
            "execution_rate": round(overall_rate, 4),
            "status": status,
            "anomaly_reason": anomaly_reason,
        }
    )
    return rows


def _rebuild_execution_rate(db_path: str, config: dict) -> pd.DataFrame:
    projects = query_df(db_path, "SELECT project_id, start_date, end_date FROM projects")
    budget_total = query_df(db_path, "SELECT project_id, budget_id, approved_budget_total FROM budget_total")
    budget_item = query_df(db_path, "SELECT budget_id, cost_category, approved_amount FROM budget_item")
    expense_detail = query_df(db_path, "SELECT * FROM expense_detail")

    if projects.empty:
        return pd.DataFrame(
            columns=[
                "stat_id",
                "project_id",
                "cost_category",
                "period_type",
                "period_start",
                "period_end",
                "budget_amount",
                "valid_expense",
                "execution_rate",
                "status",
                "anomaly_reason",
            ]
        )

    rows = []
    for _, proj in projects.iterrows():
        pid = proj["project_id"]
        start_date = str(proj.get("start_date", "") or "")
        end_date = str(proj.get("end_date", "") or "")
        bud_ids = budget_total[budget_total["project_id"] == pid]["budget_id"].tolist() if not budget_total.empty else []
        items_df = budget_item[budget_item["budget_id"].isin(bud_ids)] if not budget_item.empty and bud_ids else pd.DataFrame()
        budget_items = items_df.to_dict(orient="records") if not items_df.empty else []
        total_budget_val = float(budget_total[budget_total["project_id"] == pid]["approved_budget_total"].sum()) if not budget_total.empty else 0.0
        expense_rows = (
            expense_detail[expense_detail["project_id"] == pid].to_dict(orient="records")
            if not expense_detail.empty
            else []
        )
        rows.extend(
            _compute_execution_rate(
                pid,
                budget_items,
                expense_rows,
                config,
                total_budget_val,
                start_date=start_date,
                end_date=end_date,
            )
        )

    return pd.DataFrame(rows)


def _sync_all_data(run_ai: bool = False) -> dict:
    data_dir = APP_CONFIG.get("output", {}).get("data_dir", "data")
    if not os.path.isabs(data_dir):
        data_dir = os.path.join(BASE_DIR, data_dir)
    ensure_dir(data_dir)

    projects = query_df(DB_PATH, "SELECT * FROM projects")
    budget_total = query_df(DB_PATH, "SELECT * FROM budget_total")
    expense_detail = query_df(DB_PATH, "SELECT * FROM expense_detail")
    voucher = query_df(DB_PATH, "SELECT * FROM voucher")
    multimodal = query_df(DB_PATH, "SELECT * FROM multimodal_evidence")

    exec_df = _rebuild_execution_rate(DB_PATH, APP_CONFIG)
    snapshot_df = build_finance_snapshots(projects, budget_total, expense_detail, APP_CONFIG)

    analysis_df = pd.DataFrame()
    opt_df = pd.DataFrame()
    decision_df = pd.DataFrame()
    if run_ai:
        analysis_df = build_analysis_report(projects, budget_total, exec_df, expense_detail, voucher, multimodal, APP_CONFIG)
        opt_df = build_optimization_plan(projects, budget_total, analysis_df, APP_CONFIG)
        decision_rows = []
        for _, proj in projects.iterrows():
            pid = str(proj.get("project_id", ""))
            if not pid:
                continue
            row = analysis_df[analysis_df["project_id"] == pid] if not analysis_df.empty else pd.DataFrame()
            anomaly_score = float(row.iloc[0].get("anomaly_score", 0)) if not row.empty else 0.0
            performance_score = float(row.iloc[0].get("performance_score", 0)) if not row.empty else 0.0
            fusion = _resolve_governance_decision(
                pid,
                proj,
                str(proj.get("risk_level", "auto")),
                anomaly_score,
                performance_score,
                None,
                DB_PATH,
                APP_CONFIG,
            )
            decision_rows.append(
                {
                    "decision_id": "GD" + datetime.now().strftime("%Y%m%d%H%M%S%f") + pid[-4:],
                    "project_id": pid,
                    "decision": fusion.get("decision", ""),
                    "score": float(fusion.get("score", 0)),
                    "precedence": fusion.get("precedence", ""),
                    "conflicts_json": json.dumps(fusion.get("conflicts", []), ensure_ascii=False),
                    "evidence_json": json.dumps(fusion.get("evidence", []), ensure_ascii=False),
                    "created_at": _now(),
                    "source": "ai_fusion",
                }
            )
        decision_df = pd.DataFrame(decision_rows)

    conn = connect(DB_PATH)
    replace_table(conn, "execution_rate", exec_df)
    replace_table(conn, "finance_snapshot", snapshot_df)
    if run_ai:
        replace_table(conn, "ai_analysis", analysis_df)
        replace_table(conn, "resource_optimization", opt_df)
        replace_table(conn, "governance_decision", decision_df)
    conn.commit()
    conn.close()

    process_scan = _empty_process_scan_result(*_resolve_process_deadline_thresholds(_load_policy_reference()))
    try:
        process_scan = _scan_process_deadlines(project_id=None, create_tasks=True, actor_role="auditor")
    except Exception as e:
        process_scan["error"] = str(e)

    # Export all tables to CSV to keep data files synced
    _export_tables_to_csv(data_dir)

    return {
        "execution_rate_rows": int(len(exec_df)),
        "snapshot_rows": int(len(snapshot_df)) if not snapshot_df.empty else 0,
        "analysis_rows": int(len(analysis_df)) if run_ai else 0,
        "governance_rows": int(len(decision_df)) if run_ai else 0,
        "process_deadline": {
            "projects": int(process_scan.get("summary", {}).get("projects", 0)),
            "checks": int(process_scan.get("summary", {}).get("checks", 0)),
            "overdue": int(process_scan.get("summary", {}).get("overdue", 0)),
            "warn": int(process_scan.get("summary", {}).get("warn", 0)),
            "tasks_created": int(process_scan.get("tasks", {}).get("created", 0)),
            "tasks_skipped": int(process_scan.get("tasks", {}).get("skipped", 0)),
        },
    }


def _twin_baseline(project_id: Optional[str] = None) -> tuple[list[dict], dict]:
    cond = ""
    params: list[object] = []
    if project_id:
        cond = " WHERE project_id = ?"
        params = [project_id]

    projects = query_df(DB_PATH, f"SELECT project_id, project_name, risk_level, risk_score FROM projects{cond}", params)
    if projects.empty:
        return [], {
            "project_count": 0,
            "total_budget": 0.0,
            "avg_execution_rate": 0.0,
            "avg_anomaly_score": 0.0,
            "avg_performance_score": 0.0,
            "close_rate": 0.0,
            "high_risk_projects": 0,
        }

    pid_list = projects["project_id"].astype(str).tolist()
    placeholders = ",".join(["?"] * len(pid_list))

    budget = query_df(
        DB_PATH,
        f"SELECT project_id, approved_budget_total FROM budget_total WHERE project_id IN ({placeholders})",
        pid_list,
    )
    execution = query_df(
        DB_PATH,
        f"SELECT project_id, execution_rate FROM execution_rate WHERE cost_category = 'overall' AND project_id IN ({placeholders})",
        pid_list,
    )
    analysis = query_df(
        DB_PATH,
        f"SELECT project_id, anomaly_score, performance_score FROM ai_analysis WHERE project_id IN ({placeholders})",
        pid_list,
    )
    cases = query_df(DB_PATH, "SELECT status FROM audit_case")

    budget_map = budget.groupby("project_id")["approved_budget_total"].sum().to_dict() if not budget.empty else {}
    exec_map = execution.groupby("project_id")["execution_rate"].mean().to_dict() if not execution.empty else {}
    anom_map = analysis.groupby("project_id")["anomaly_score"].mean().to_dict() if not analysis.empty else {}
    perf_map = analysis.groupby("project_id")["performance_score"].mean().to_dict() if not analysis.empty else {}

    rows = []
    for _, row in projects.iterrows():
        pid = str(row.get("project_id", ""))
        budget_val = float(budget_map.get(pid, 0.0) or 0.0)
        exec_rate = float(exec_map.get(pid, 0.0) or 0.0)
        anomaly = float(anom_map.get(pid, abs(exec_rate - 1.0) * 100.0) or 0.0)
        perf = float(perf_map.get(pid, max(0.0, 100.0 - anomaly * 0.7)) or 0.0)
        rows.append(
            {
                "project_id": pid,
                "project_name": row.get("project_name", ""),
                "risk_level": str(row.get("risk_level", "")),
                "budget": budget_val,
                "execution_rate": exec_rate,
                "anomaly_score": max(0.0, min(100.0, anomaly)),
                "performance_score": max(0.0, min(100.0, perf)),
            }
        )

    project_count = len(rows)
    total_budget = float(sum(r["budget"] for r in rows))
    avg_exec = float(sum(r["execution_rate"] for r in rows) / max(project_count, 1))
    avg_anomaly = float(sum(r["anomaly_score"] for r in rows) / max(project_count, 1))
    avg_perf = float(sum(r["performance_score"] for r in rows) / max(project_count, 1))
    high_risk = int(
        sum(
            1
            for r in rows
            if r["anomaly_score"] >= 70 or str(r.get("risk_level", "")).strip().lower() in ("high", "高")
        )
    )
    closed = int((cases["status"] == "closed").sum()) if not cases.empty else 0
    total_cases = int(len(cases))
    close_rate = closed / max(total_cases, 1) if total_cases else 0.0

    baseline = {
        "project_count": project_count,
        "total_budget": round(total_budget, 2),
        "avg_execution_rate": round(avg_exec, 4),
        "avg_anomaly_score": round(avg_anomaly, 2),
        "avg_performance_score": round(avg_perf, 2),
        "close_rate": round(close_rate, 4),
        "high_risk_projects": high_risk,
    }
    return rows, baseline


def _default_twin_strategies() -> list[dict]:
    return [
        {
            "id": "conservative",
            "name": "保守收缩",
            "budget_factor": 0.95,
            "efficiency_gain": 0.02,
            "risk_reduction": 0.03,
            "close_rate_gain": 0.03,
            "note": "压缩预算，优先控制风险，适合财政压力阶段。",
        },
        {
            "id": "balanced",
            "name": "平衡优化",
            "budget_factor": 1.00,
            "efficiency_gain": 0.06,
            "risk_reduction": 0.08,
            "close_rate_gain": 0.08,
            "note": "保持预算规模，通过流程优化提升绩效与闭环。",
        },
        {
            "id": "aggressive",
            "name": "进取投入",
            "budget_factor": 1.08,
            "efficiency_gain": 0.10,
            "risk_reduction": 0.10,
            "close_rate_gain": 0.12,
            "note": "增加投入换取增长，但需要更强审计与治理约束。",
        },
    ]


def _simulate_twin_strategies(
    baseline_rows: list[dict],
    baseline_metrics: dict,
    strategies: list[dict],
) -> dict:
    if not baseline_rows:
        return {"baseline": baseline_metrics, "strategies": [], "recommended_id": ""}

    strategy_rows = []
    for s in strategies:
        budget_factor = float(s.get("budget_factor", 1.0))
        efficiency_gain = float(s.get("efficiency_gain", 0.0))
        risk_reduction = float(s.get("risk_reduction", 0.0))
        close_rate_gain = float(s.get("close_rate_gain", 0.0))

        proj_metrics = []
        for r in baseline_rows:
            new_budget = max(0.0, r["budget"] * budget_factor)
            new_exec = max(0.0, min(1.5, r["execution_rate"] * (1.0 + efficiency_gain)))
            new_anomaly = max(0.0, min(100.0, r["anomaly_score"] * (1.0 - risk_reduction)))
            perf_boost = efficiency_gain * 35.0 + risk_reduction * 25.0
            new_perf = max(0.0, min(100.0, r["performance_score"] + perf_boost))
            proj_metrics.append((new_budget, new_exec, new_anomaly, new_perf))

        count = len(proj_metrics)
        total_budget = sum(x[0] for x in proj_metrics)
        avg_exec = sum(x[1] for x in proj_metrics) / max(count, 1)
        avg_anom = sum(x[2] for x in proj_metrics) / max(count, 1)
        avg_perf = sum(x[3] for x in proj_metrics) / max(count, 1)
        high_risk = int(sum(1 for _, _, anom, _ in proj_metrics if anom >= 70))
        close_rate = max(0.0, min(1.0, float(baseline_metrics.get("close_rate", 0.0)) + close_rate_gain))
        budget_change_pct = (
            (total_budget - float(baseline_metrics.get("total_budget", 0.0))) / max(float(baseline_metrics.get("total_budget", 0.0)), 1e-6)
        )

        rank_score = avg_perf - avg_anom * 0.45 + close_rate * 40 - abs(budget_change_pct) * 12
        strategy_rows.append(
            {
                "id": s.get("id", ""),
                "name": s.get("name", ""),
                "note": s.get("note", ""),
                "params": {
                    "budget_factor": round(budget_factor, 4),
                    "efficiency_gain": round(efficiency_gain, 4),
                    "risk_reduction": round(risk_reduction, 4),
                    "close_rate_gain": round(close_rate_gain, 4),
                },
                "metrics": {
                    "project_count": count,
                    "total_budget": round(total_budget, 2),
                    "budget_change_pct": round(budget_change_pct, 4),
                    "avg_execution_rate": round(avg_exec, 4),
                    "avg_anomaly_score": round(avg_anom, 2),
                    "avg_performance_score": round(avg_perf, 2),
                    "high_risk_projects": high_risk,
                    "close_rate": round(close_rate, 4),
                },
                "rank_score": round(rank_score, 3),
            }
        )

    strategy_rows = sorted(strategy_rows, key=lambda x: x.get("rank_score", 0), reverse=True)
    recommended_id = strategy_rows[0]["id"] if strategy_rows else ""
    return {
        "baseline": baseline_metrics,
        "strategies": strategy_rows,
        "recommended_id": recommended_id,
        "generated_at": _now(),
    }


def _build_evidence_verify_report(project_id: Optional[str] = None) -> dict:
    expense_sql = "SELECT expense_id, project_id, amount, expense_date, payee FROM expense_detail"
    params = []
    if project_id:
        expense_sql += " WHERE project_id = ?"
        params.append(project_id)
    expenses = query_df(DB_PATH, expense_sql, params)
    if expenses.empty:
        return {
            "generated_at": _now(),
            "project_id": project_id or "",
            "summary": {"total_expenses": 0, "passed": 0, "warning": 0, "failed": 0, "coverage_score": 0.0},
            "rows": [],
        }

    expense_ids = expenses["expense_id"].astype(str).tolist()
    placeholders = ",".join(["?"] * len(expense_ids))
    vouchers = query_df(
        DB_PATH,
        f"SELECT expense_id, file_hash FROM voucher WHERE expense_id IN ({placeholders})",
        expense_ids,
    )
    multimodal = query_df(
        DB_PATH,
        f"SELECT expense_id, feature_hash FROM multimodal_evidence WHERE expense_id IN ({placeholders})",
        expense_ids,
    )
    structured = query_df(
        DB_PATH,
        f"SELECT expense_id FROM evidence_structured WHERE expense_id IN ({placeholders})",
        expense_ids,
    )
    hash_rows = query_df(
        DB_PATH,
        f"SELECT expense_id, voucher_hash, multimodal_hash, chain_time, chain_tx_id FROM audit_hash WHERE expense_id IN ({placeholders})",
        expense_ids,
    )
    chain_status_map = _build_chain_status_map(expense_ids)

    voucher_group = vouchers.groupby("expense_id")["file_hash"].apply(list).to_dict() if not vouchers.empty else {}
    mm_group = multimodal.groupby("expense_id")["feature_hash"].apply(list).to_dict() if not multimodal.empty else {}
    struct_set = set(structured["expense_id"].astype(str).tolist()) if not structured.empty else set()
    hash_group = hash_rows.groupby("expense_id").apply(lambda x: x.to_dict(orient="records")).to_dict() if not hash_rows.empty else {}

    out_rows = []
    for _, exp in expenses.iterrows():
        eid = str(exp.get("expense_id", ""))
        has_voucher = eid in voucher_group and len(voucher_group.get(eid, [])) > 0
        has_mm = eid in mm_group and len(mm_group.get(eid, [])) > 0
        has_structured = eid in struct_set
        hash_list = hash_group.get(eid, [])
        has_hash = len(hash_list) > 0
        chain_meta = chain_status_map.get(eid, {})
        has_chain_events = int(chain_meta.get("event_count", 0)) > 0
        chain_integrity_ok = bool(chain_meta.get("integrity_ok", False))

        hash_ok = False
        if has_hash:
            row = hash_list[0]
            has_chain = bool(str(row.get("chain_time", "")).strip() and str(row.get("chain_tx_id", "")).strip())
            voucher_hash_ok = (not has_voucher) or bool(str(row.get("voucher_hash", "")).strip())
            mm_hash_ok = (not has_mm) or bool(str(row.get("multimodal_hash", "")).strip())
            hash_ok = has_chain and voucher_hash_ok and mm_hash_ok

        score = 0
        score += 30 if has_voucher else 0
        score += 25 if has_mm else 0
        score += 20 if has_structured else 0
        score += 15 if has_hash else 0
        score += 10 if hash_ok else 0
        score += 5 if has_chain_events else 0
        score += 5 if chain_integrity_ok else 0
        score = min(score, 100)

        issues = []
        if not has_voucher:
            issues.append("missing_voucher")
        if not has_mm:
            issues.append("missing_multimodal")
        if not has_structured:
            issues.append("missing_structured_evidence")
        if not has_hash:
            issues.append("missing_audit_hash")
        elif not hash_ok:
            issues.append("hash_link_incomplete")
        if not has_chain_events:
            issues.append("missing_chain_event")
        elif not chain_integrity_ok:
            issues.extend(chain_meta.get("issues", []) or ["chain_integrity_failed"])

        if score >= 80:
            status = "passed"
        elif score >= 60:
            status = "warning"
        else:
            status = "failed"

        out_rows.append(
            {
                "expense_id": eid,
                "project_id": str(exp.get("project_id", "")),
                "amount": round(float(exp.get("amount", 0) or 0), 2),
                "expense_date": str(exp.get("expense_date", "")),
                "payee": str(exp.get("payee", "")),
                "has_voucher": has_voucher,
                "has_multimodal": has_mm,
                "has_structured": has_structured,
                "has_hash_record": has_hash,
                "hash_chain_ok": hash_ok,
                "has_chain_events": has_chain_events,
                "chain_event_count": int(chain_meta.get("event_count", 0)),
                "chain_integrity_ok": chain_integrity_ok,
                "latest_chain_tx_id": str(chain_meta.get("latest_chain_tx_id", "")),
                "latest_block_hash": str(chain_meta.get("latest_block_hash", "")),
                "verify_score": score,
                "status": status,
                "issues": issues,
            }
        )

    total = len(out_rows)
    passed = sum(1 for r in out_rows if r["status"] == "passed")
    warning = sum(1 for r in out_rows if r["status"] == "warning")
    failed = sum(1 for r in out_rows if r["status"] == "failed")
    coverage_score = round(sum(r["verify_score"] for r in out_rows) / max(total, 1), 2)
    return {
        "generated_at": _now(),
        "project_id": project_id or "",
        "summary": {
            "total_expenses": total,
            "passed": passed,
            "warning": warning,
            "failed": failed,
            "coverage_score": coverage_score,
        },
        "rows": out_rows,
    }


def _build_chain_verify_report(project_id: Optional[str] = None) -> dict:
    expense_sql = "SELECT expense_id, project_id FROM expense_detail"
    params: list[object] = []
    if project_id:
        expense_sql += " WHERE project_id = ?"
        params.append(project_id)
    expenses = query_df(DB_PATH, expense_sql, params)
    if expenses.empty:
        return {
            "generated_at": _now(),
            "project_id": project_id or "",
            "summary": {"total_expenses": 0, "has_chain": 0, "integrity_ok": 0, "integrity_failed": 0},
            "rows": [],
        }

    expense_ids = expenses["expense_id"].astype(str).tolist()
    chain_map = _build_chain_status_map(expense_ids)
    placeholders = ",".join(["?"] * len(expense_ids))
    hash_df = query_df(
        DB_PATH,
        f"SELECT expense_id, chain_time, chain_tx_id FROM audit_hash WHERE expense_id IN ({placeholders})",
        expense_ids,
    )
    hash_map = hash_df.groupby("expense_id").tail(1).set_index("expense_id").to_dict("index") if not hash_df.empty else {}

    rows = []
    for _, row in expenses.iterrows():
        eid = str(row.get("expense_id", ""))
        meta = chain_map.get(eid, {})
        hrow = hash_map.get(eid, {})
        has_chain = int(meta.get("event_count", 0)) > 0
        integrity_ok = bool(meta.get("integrity_ok", False))
        rows.append(
            {
                "expense_id": eid,
                "project_id": str(row.get("project_id", "")),
                "event_count": int(meta.get("event_count", 0)),
                "integrity_ok": integrity_ok,
                "issues": meta.get("issues", []),
                "latest_chain_tx_id": str(meta.get("latest_chain_tx_id", "") or hrow.get("chain_tx_id", "")),
                "latest_chain_time": str(meta.get("latest_chain_time", "") or hrow.get("chain_time", "")),
                "latest_block_hash": str(meta.get("latest_block_hash", "")),
                "status": "ok" if has_chain and integrity_ok else ("warn" if has_chain else "missing"),
            }
        )

    total = len(rows)
    has_chain_cnt = sum(1 for r in rows if r["event_count"] > 0)
    ok_cnt = sum(1 for r in rows if r["event_count"] > 0 and r["integrity_ok"])
    failed_cnt = sum(1 for r in rows if r["event_count"] > 0 and not r["integrity_ok"])
    return {
        "generated_at": _now(),
        "project_id": project_id or "",
        "summary": {
            "total_expenses": total,
            "has_chain": has_chain_cnt,
            "integrity_ok": ok_cnt,
            "integrity_failed": failed_cnt,
        },
        "rows": rows,
    }


def _clip_text(val: object, limit: int = 120) -> str:
    text = str(val or "").replace("\n", " ").strip()
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)] + "..."


def _build_project_report_payload(pid: str, role_val: str, user_id: str, dept_id: str) -> dict:
    project_df = query_df(DB_PATH, "SELECT * FROM projects WHERE project_id = ?", [pid])
    if project_df.empty:
        raise HTTPException(status_code=404, detail="project not found")
    scoped = _filter_projects_for_role(project_df, role_val, user_id, dept_id)
    if scoped.empty:
        raise HTTPException(status_code=403, detail="No access to this project")

    project = scoped.iloc[0].to_dict()
    budget_total = query_df(DB_PATH, "SELECT * FROM budget_total WHERE project_id = ?", [pid])
    budget_item = query_df(
        DB_PATH,
        "SELECT * FROM budget_item WHERE budget_id IN (SELECT budget_id FROM budget_total WHERE project_id = ?)",
        [pid],
    )
    expense = query_df(DB_PATH, "SELECT * FROM expense_detail WHERE project_id = ?", [pid])
    execution = query_df(DB_PATH, "SELECT * FROM execution_rate WHERE project_id = ?", [pid])
    ai_df = query_df(DB_PATH, "SELECT * FROM ai_analysis WHERE project_id = ? ORDER BY created_at DESC LIMIT 1", [pid])
    gov_df = query_df(DB_PATH, "SELECT * FROM governance_decision WHERE project_id = ? ORDER BY created_at DESC LIMIT 1", [pid])
    structured = query_df(DB_PATH, "SELECT * FROM evidence_structured WHERE project_id = ? ORDER BY created_at DESC", [pid])
    rule_reviews = query_df(
        DB_PATH,
        "SELECT * FROM rule_review_task WHERE project_id = ? ORDER BY created_at DESC LIMIT 10",
        [pid],
    )
    action_logs = query_df(
        DB_PATH,
        "SELECT * FROM action_log WHERE project_id = ? ORDER BY created_at DESC LIMIT 30",
        [pid],
    )
    checks = _project_rule_checks(pid, role_val=role_val)
    evidence_verify = _build_evidence_verify_report(project_id=pid)
    chain_verify = _build_chain_verify_report(project_id=pid)

    ai_row = ai_df.iloc[0].to_dict() if not ai_df.empty else {}
    governance = gov_df.iloc[0].to_dict() if not gov_df.empty else {}
    try:
        kpi = json.loads(str(ai_row.get("kpi_breakdown", "") or "{}"))
        if not isinstance(kpi, dict):
            kpi = {}
    except Exception:
        kpi = {}
    try:
        anomaly = json.loads(str(ai_row.get("anomaly_detail", "") or "{}"))
        if not isinstance(anomaly, dict):
            anomaly = {}
    except Exception:
        anomaly = {}

    summary = {
        "project_id": str(project.get("project_id", "")),
        "project_name": str(project.get("project_name", "")),
        "project_type": str(project.get("project_type", "")),
        "dept_id": str(project.get("dept_id", "")),
        "leader_id": str(project.get("leader_id", "")),
        "status": str(project.get("status", "")),
        "risk_level": str(project.get("risk_level", "")),
        "risk_score": _safe_float(project.get("risk_score", 0)),
        "risk_reason": str(project.get("risk_reason", "")),
        "start_date": str(project.get("start_date", "")),
        "end_date": str(project.get("end_date", "")),
        "total_budget": _safe_float(budget_total["approved_budget_total"].fillna(0).sum()) if not budget_total.empty else 0.0,
        "total_expense": _safe_float(expense["amount"].fillna(0).sum()) if not expense.empty else 0.0,
        "execution_overall": (
            _safe_float(execution[execution["cost_category"].astype(str) == "overall"]["execution_rate"].tail(1).mean())
            if not execution.empty and "cost_category" in execution.columns
            else 0.0
        ),
        "governance_decision": str(governance.get("decision", "")),
        "governance_score": _safe_float(governance.get("score", 0)),
        "ai_summary": str(ai_row.get("ai_summary", "")),
    }

    return {
        "generated_at": _now(),
        "summary": summary,
        "budget_item": budget_item.fillna("").to_dict(orient="records"),
        "expense_detail": expense.fillna("").to_dict(orient="records"),
        "execution_rate": execution.fillna("").to_dict(orient="records"),
        "kpi": kpi,
        "anomaly": anomaly,
        "rule_checks": checks,
        "rule_reviews": rule_reviews.fillna("").to_dict(orient="records"),
        "action_logs": action_logs.fillna("").to_dict(orient="records"),
        "evidence_verify": evidence_verify,
        "chain_verify": chain_verify,
        "structured_evidence": structured.fillna("").to_dict(orient="records"),
    }


def _build_project_pdf_report(payload: dict) -> bytes:
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF dependency missing: {e}")

    font_name = "Helvetica"
    font_candidates = [
        ("MicrosoftYaHei", r"C:\Windows\Fonts\msyh.ttf"),
        ("SimHei", r"C:\Windows\Fonts\simhei.ttf"),
        ("SimSun", r"C:\Windows\Fonts\simsun.ttc"),
    ]
    for fname, fpath in font_candidates:
        try:
            if os.path.exists(fpath):
                pdfmetrics.registerFont(TTFont(fname, fpath))
                font_name = fname
                break
        except Exception:
            continue

    def _mk_table(header: list[str], rows: list[list[object]], col_widths: list[float] | None = None) -> Table:
        data = [header] + rows
        table = Table(data, colWidths=col_widths, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("FONTNAME", (0, 0), (-1, -1), font_name),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef3fb")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1d3557")),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d5dde8")),
                    ("ALIGN", (0, 0), (-1, 0), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        return table

    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            name="ReportTitle",
            fontName=font_name,
            fontSize=17,
            leading=21,
            textColor=colors.HexColor("#0f2948"),
            spaceAfter=8,
        )
    )
    styles.add(
        ParagraphStyle(
            name="ReportH2",
            fontName=font_name,
            fontSize=11.5,
            leading=15,
            textColor=colors.HexColor("#1f3d66"),
            spaceBefore=10,
            spaceAfter=5,
        )
    )
    styles.add(
        ParagraphStyle(
            name="ReportBody",
            fontName=font_name,
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#1f2937"),
        )
    )

    summary = payload.get("summary", {})
    verify = payload.get("evidence_verify", {})
    chain = payload.get("chain_verify", {})
    checks = payload.get("rule_checks", {})

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"ProjectReport_{summary.get('project_id', '')}",
    )

    story = []
    story.append(Paragraph("Campus Governance Project Report", styles["ReportTitle"]))
    story.append(
        Paragraph(
            f"Generated at: {payload.get('generated_at', '')} | Project: {_clip_text(summary.get('project_id', ''), 40)}",
            styles["ReportBody"],
        )
    )
    story.append(Spacer(1, 6))

    story.append(Paragraph("1) Project Summary", styles["ReportH2"]))
    basic_rows = [
        ["Project Name", _clip_text(summary.get("project_name", ""), 55), "Dept", _clip_text(summary.get("dept_id", ""), 24)],
        ["Leader", _clip_text(summary.get("leader_id", ""), 24), "Status", _clip_text(summary.get("status", ""), 24)],
        ["Type", _clip_text(summary.get("project_type", ""), 20), "Risk", f"{summary.get('risk_level', '')} ({_safe_float(summary.get('risk_score', 0)):.1f})"],
        ["Period", f"{summary.get('start_date', '')} ~ {summary.get('end_date', '')}", "Execution", f"{_safe_float(summary.get('execution_overall', 0)) * 100:.1f}%"],
        ["Budget", f"{_safe_float(summary.get('total_budget', 0)):.2f}", "Expense", f"{_safe_float(summary.get('total_expense', 0)):.2f}"],
    ]
    story.append(_mk_table(["Field", "Value", "Field", "Value"], basic_rows, [28 * mm, 72 * mm, 28 * mm, 52 * mm]))
    if summary.get("risk_reason"):
        story.append(Spacer(1, 4))
        story.append(Paragraph(f"Risk Reason: {_clip_text(summary.get('risk_reason', ''), 240)}", styles["ReportBody"]))
    if summary.get("ai_summary"):
        story.append(Paragraph(f"AI Summary: {_clip_text(summary.get('ai_summary', ''), 240)}", styles["ReportBody"]))

    # Change timeline (lifecycle trace)
    story.append(Paragraph("1b) Change Timeline", styles["ReportH2"]))
    log_rows = []
    for row in (payload.get("action_logs", []) or [])[:12]:
        log_rows.append(
            [
                _clip_text(row.get("created_at", ""), 19),
                _clip_text(row.get("actor_role", ""), 10),
                _clip_text(row.get("action", ""), 18),
                _clip_text(row.get("note", ""), 60),
            ]
        )
    if log_rows:
        story.append(_mk_table(["Time", "Role", "Action", "Note"], log_rows, [26 * mm, 18 * mm, 30 * mm, 96 * mm]))
    else:
        story.append(Paragraph("No change events logged.", styles["ReportBody"]))

    story.append(Paragraph("2) Rule Compliance", styles["ReportH2"]))
    rc_summary = checks.get("summary", {})
    story.append(
        Paragraph(
            f"Total {int(rc_summary.get('total', 0))}, Red {int(rc_summary.get('red', 0))}, Yellow {int(rc_summary.get('yellow', 0))}, Pass {int(rc_summary.get('pass', 0))}",
            styles["ReportBody"],
        )
    )
    rule_rows = []
    for row in (checks.get("rows", []) or [])[:20]:
        issues = row.get("issues", [])
        if isinstance(issues, list):
            issue_text = "; ".join([_clip_text(x, 36) for x in issues]) if issues else "pass"
        else:
            issue_text = _clip_text(issues, 60)
        rule_rows.append(
            [
                _clip_text(row.get("expense_id", ""), 18),
                _clip_text(row.get("cost_category_label", row.get("cost_category", "")), 14),
                f"{_safe_float(row.get('amount', 0)):.2f}",
                _clip_text(row.get("level", ""), 10),
                _clip_text(issue_text, 62),
            ]
        )
    if rule_rows:
        story.append(_mk_table(["Expense", "Category", "Amount", "Level", "Issues"], rule_rows, [25 * mm, 22 * mm, 22 * mm, 18 * mm, 73 * mm]))
    else:
        story.append(Paragraph("No rule check rows.", styles["ReportBody"]))

    # Human review / override for AI rule engine
    story.append(Paragraph("2b) Human Review (Rule Engine)", styles["ReportH2"]))
    review_rows = []
    for row in (payload.get("rule_reviews", []) or [])[:10]:
        ai_res = _safe_json_dict(row.get("ai_result_json", ""))
        final_res = _safe_json_dict(row.get("final_result_json", ""))
        ai_sum = _clip_text(ai_res.get("summary", ""), 60) if isinstance(ai_res, dict) else ""
        final_sum = _clip_text(final_res.get("summary", ""), 60) if isinstance(final_res, dict) else ""
        review_rows.append(
            [
                _clip_text(row.get("review_id", ""), 14),
                _clip_text(row.get("expense_id", ""), 14),
                _clip_text(row.get("review_status", ""), 10),
                _clip_text(row.get("review_decision", ""), 10),
                ai_sum,
                final_sum or ai_sum,
            ]
        )
    if review_rows:
        story.append(
            _mk_table(
                ["Review", "Expense", "Status", "Decision", "AI Summary", "Final Summary"],
                review_rows,
                [20 * mm, 22 * mm, 18 * mm, 18 * mm, 55 * mm, 55 * mm],
            )
        )
    else:
        story.append(Paragraph("No human review tasks.", styles["ReportBody"]))

    story.append(Paragraph("3) AI KPI & Anomaly", styles["ReportH2"]))
    kpi = payload.get("kpi", {}) or {}
    anomaly = payload.get("anomaly", {}) or {}
    kpi_rows = [[_clip_text(k, 28), _clip_text(v, 40), _clip_text(a, 28), _clip_text(b, 40)] for (k, v), (a, b) in zip(list(kpi.items())[:10], list(anomaly.items())[:10])]
    if not kpi_rows:
        if kpi or anomaly:
            for k, v in list(kpi.items())[:12]:
                kpi_rows.append([_clip_text(k, 28), _clip_text(v, 40), "", ""])
            for k, v in list(anomaly.items())[:12]:
                kpi_rows.append(["", "", _clip_text(k, 28), _clip_text(v, 40)])
        else:
            kpi_rows = [["--", "--", "--", "--"]]
    story.append(_mk_table(["KPI", "Value", "Anomaly", "Value"], kpi_rows, [35 * mm, 45 * mm, 35 * mm, 45 * mm]))

    story.append(Paragraph("4) Evidence & Chain", styles["ReportH2"]))
    verify_summary = verify.get("summary", {}) if isinstance(verify, dict) else {}
    chain_summary = chain.get("summary", {}) if isinstance(chain, dict) else {}
    story.append(
        _mk_table(
            ["Metric", "Value", "Metric", "Value"],
            [
                ["Evidence Total", verify_summary.get("total_expenses", 0), "Coverage Score", verify_summary.get("coverage_score", 0)],
                ["Evidence Passed", verify_summary.get("passed", 0), "Evidence Failed", verify_summary.get("failed", 0)],
                ["Chain Total", chain_summary.get("total_expenses", 0), "Chain OK", chain_summary.get("integrity_ok", 0)],
                ["Chain Failed", chain_summary.get("integrity_failed", 0), "Has Chain", chain_summary.get("has_chain", 0)],
            ],
            [35 * mm, 45 * mm, 35 * mm, 45 * mm],
        )
    )

    ev_rows = []
    for row in (verify.get("rows", []) or [])[:18]:
        issues = row.get("issues", [])
        issues_txt = "; ".join(issues) if isinstance(issues, list) else str(issues or "")
        ev_rows.append(
            [
                _clip_text(row.get("expense_id", ""), 16),
                _clip_text(row.get("status", ""), 10),
                int(_safe_float(row.get("verify_score", 0))),
                "Y" if row.get("has_chain_events") else "N",
                "Y" if row.get("chain_integrity_ok") else "N",
                _clip_text(issues_txt, 55),
            ]
        )
    if ev_rows:
        story.append(_mk_table(["Expense", "Status", "Score", "Chain", "Integrity", "Issues"], ev_rows, [22 * mm, 18 * mm, 14 * mm, 12 * mm, 16 * mm, 78 * mm]))

    story.append(Paragraph("5) Structured Multimodal Evidence", styles["ReportH2"]))
    mm_rows = []
    for row in (payload.get("structured_evidence", []) or [])[:20]:
        mm_rows.append(
            [
                _clip_text(row.get("evidence_id", ""), 16),
                _clip_text(row.get("evidence_type", ""), 10),
                _clip_text(row.get("scene_label", ""), 22),
                f"{_safe_float(row.get('confidence', 0)):.2f}",
                _clip_text(row.get("keywords_json", ""), 45),
            ]
        )
    if mm_rows:
        story.append(_mk_table(["Evidence", "Type", "Scene", "Conf", "Keywords"], mm_rows, [24 * mm, 16 * mm, 34 * mm, 14 * mm, 72 * mm]))
    else:
        story.append(Paragraph("No structured multimodal evidence.", styles["ReportBody"]))

    story.append(Spacer(1, 6))
    story.append(Paragraph("Report format: fixed 5-section audit layout, generated by backend.", styles["ReportBody"]))
    doc.build(story)
    buffer.seek(0)
    return buffer.read()


def _safe_json_dict(raw: object) -> dict:
    if isinstance(raw, dict):
        return raw
    text = str(raw or "").strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _safe_json_list(raw: object) -> list:
    if isinstance(raw, list):
        return raw
    text = str(raw or "").strip()
    if not text:
        return []
    try:
        data = json.loads(text)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _build_multimodal_eval_report(project_id: Optional[str] = None, threshold: float = 0.75) -> dict:
    threshold = max(0.0, min(float(threshold), 1.0))
    sql = """
        SELECT
            me.evidence_id,
            me.expense_id,
            me.evidence_type,
            me.confidence,
            me.extracted_info,
            me.ai_summary,
            ed.project_id,
            ed.cost_category,
            ed.expense_date,
            ed.payee
        FROM multimodal_evidence me
        LEFT JOIN expense_detail ed ON me.expense_id = ed.expense_id
    """
    params: list[object] = []
    if project_id:
        sql += " WHERE ed.project_id = ?"
        params.append(project_id)
    sql += " ORDER BY me.evidence_id DESC"
    mm = query_df(DB_PATH, sql, params)

    if mm.empty:
        return {
            "generated_at": _now(),
            "project_id": project_id or "",
            "threshold": threshold,
            "summary": {
                "total": 0,
                "ok": 0,
                "warn": 0,
                "error": 0,
                "avg_confidence": 0.0,
                "low_confidence": 0,
                "invalid_info": 0,
            },
            "type_breakdown": [],
            "rows": [],
        }

    evidence_ids = mm["evidence_id"].astype(str).tolist()
    placeholders = ",".join(["?"] * len(evidence_ids))
    st = query_df(
        DB_PATH,
        f"SELECT evidence_id, scene_label, people_count, transcript, keywords_json, created_at FROM evidence_structured WHERE evidence_id IN ({placeholders})",
        evidence_ids,
    )
    st_map = {}
    if not st.empty:
        for _, row in st.iterrows():
            st_map[str(row.get("evidence_id", ""))] = row.to_dict()

    out_rows = []
    for _, row in mm.iterrows():
        ev_id = str(row.get("evidence_id", ""))
        info = _safe_json_dict(row.get("extracted_info", ""))
        st_row = st_map.get(ev_id, {})
        evidence_type = str(row.get("evidence_type", "") or "")
        confidence = _safe_float(row.get("confidence", 0.0))
        scene = str(st_row.get("scene_label") or info.get("scene") or info.get("scene_label") or "")
        transcript = str(st_row.get("transcript") or info.get("transcript") or "")
        people_raw = st_row.get("people_count")
        if people_raw is None:
            people_raw = info.get("people_count")
        people_count = int(people_raw) if isinstance(people_raw, (int, float)) else None

        keywords = _safe_json_list(st_row.get("keywords_json", []))
        if not keywords and isinstance(info.get("keywords"), list):
            keywords = [str(x).strip() for x in info.get("keywords", []) if str(x).strip()]

        issues = []
        if not info:
            issues.append("extracted_info_empty_or_invalid")
        if confidence < threshold:
            issues.append("low_confidence")
        if evidence_type == "image" and not scene:
            issues.append("image_scene_missing")
        if evidence_type in ("audio", "text") and not transcript and not str(row.get("ai_summary", "")).strip():
            issues.append("audio_or_text_missing_summary")
        if not keywords:
            issues.append("keywords_missing")

        if not issues:
            status = "ok"
        elif len(issues) == 1:
            status = "warn"
        else:
            status = "error"

        out_rows.append(
            {
                "evidence_id": ev_id,
                "expense_id": str(row.get("expense_id", "")),
                "project_id": str(row.get("project_id", "")),
                "evidence_type": evidence_type,
                "cost_category": str(row.get("cost_category", "")),
                "expense_date": str(row.get("expense_date", "")),
                "payee": str(row.get("payee", "")),
                "confidence": round(confidence, 4),
                "status": status,
                "scene_label": scene,
                "people_count": people_count,
                "transcript_len": len(transcript.strip()) if transcript else 0,
                "keywords_count": len(keywords),
                "issues": issues,
            }
        )

    total = len(out_rows)
    ok_count = sum(1 for r in out_rows if r["status"] == "ok")
    warn_count = sum(1 for r in out_rows if r["status"] == "warn")
    err_count = sum(1 for r in out_rows if r["status"] == "error")
    avg_conf = round(sum(float(r["confidence"]) for r in out_rows) / max(total, 1), 4)
    low_conf = sum(1 for r in out_rows if float(r["confidence"]) < threshold)
    invalid_info = sum(1 for r in out_rows if "extracted_info_empty_or_invalid" in r["issues"])

    type_rows = []
    type_group: dict[str, list[dict]] = {}
    for r in out_rows:
        type_group.setdefault(r["evidence_type"] or "unknown", []).append(r)
    for key, rows in sorted(type_group.items(), key=lambda x: x[0]):
        n = len(rows)
        type_rows.append(
            {
                "evidence_type": key,
                "count": n,
                "avg_confidence": round(sum(float(x["confidence"]) for x in rows) / max(n, 1), 4),
                "error_ratio": round(sum(1 for x in rows if x["status"] == "error") / max(n, 1), 4),
            }
        )

    out_rows = sorted(out_rows, key=lambda x: {"error": 0, "warn": 1, "ok": 2}.get(x["status"], 3))
    return {
        "generated_at": _now(),
        "project_id": project_id or "",
        "threshold": threshold,
        "summary": {
            "total": total,
            "ok": ok_count,
            "warn": warn_count,
            "error": err_count,
            "avg_confidence": avg_conf,
            "low_confidence": low_conf,
            "invalid_info": invalid_info,
        },
        "type_breakdown": type_rows,
        "rows": out_rows,
    }


@app.get("/")
def home():
    return FileResponse(os.path.join(FRONTEND_DIR, "HomePage.html"))


@app.get("/HomePage.html")
def home_alias():
    return FileResponse(os.path.join(FRONTEND_DIR, "HomePage.html"))


@app.get("/ProjectCenter.html")
def project_center():
    return FileResponse(os.path.join(FRONTEND_DIR, "ProjectCenter.html"))


@app.get("/AuditFlow.html")
def audit_flow():
    return FileResponse(os.path.join(FRONTEND_DIR, "AuditFlow.html"))


@app.get("/DataGovernance.html")
def data_governance():
    return FileResponse(os.path.join(FRONTEND_DIR, "DataGovernance.html"))


@app.get("/KnowledgeGraph.html")
def knowledge_graph():
    out_path = os.path.join(REPORTS_DIR, "project_graph.html")
    if not os.path.exists(out_path):
        try:
            from phase2_pipeline import run_phase2

            ensure_dir(REPORTS_DIR)
            run_phase2("data", out_path)
        except Exception:
            # Fallback placeholder to avoid breaking the server on demo machines.
            html = (
                "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'/>"
                "<meta name='viewport' content='width=device-width,initial-scale=1'/>"
                "<title>知识图谱</title></head><body style='font-family: -apple-system,BlinkMacSystemFont,Segoe UI,Roboto,Arial; padding:24px'>"
                "<h2>知识图谱暂未生成</h2>"
                "<p>请先运行数据同步/分析任务，或检查 <code>data/*.csv</code> 是否存在，然后刷新本页。</p>"
                "<p>后端会在访问本页时尝试自动生成 <code>reports/project_graph.html</code>。</p>"
                "</body></html>"
            )
            return HTMLResponse(html, status_code=200)
    return FileResponse(out_path)


@app.get("/api/health")
def api_health():
    checks = {"db": False, "rule_library": False}
    db_error = ""
    try:
        conn = connect(DB_PATH)
        conn.execute("SELECT 1")
        conn.close()
        checks["db"] = True
    except Exception as e:
        db_error = str(e)

    try:
        library = _load_rule_library()
        checks["rule_library"] = isinstance(library, dict) and isinstance(library.get("rules"), list)
    except Exception:
        checks["rule_library"] = False

    sec = _security_cfg()
    return {
        "ok": bool(checks["db"] and checks["rule_library"]),
        "time": _now(),
        "checks": checks,
        "db_path": DB_PATH,
        "db_error": db_error,
        "security": {
            "auth_required": sec.get("auth_required", False),
            "allow_header_role_fallback": sec.get("allow_header_role_fallback", True),
            "token_count": len(sec.get("token_map", {})),
        },
    }


@app.get("/api/auth/whoami")
def api_auth_whoami(request: Request, role: Optional[str] = None):
    identity = _resolve_identity(role, request)
    sec = _security_cfg()
    return {
        "role": identity.get("role", ROLE_DEFAULT),
        "user_id": identity.get("user_id", ""),
        "dept_id": identity.get("dept_id", ""),
        "auth_mode": identity.get("auth_mode", "header"),
        "api_key_present": identity.get("api_key_present", False),
        "api_key_valid": identity.get("api_key_valid", False),
        "auth_required": sec.get("auth_required", False),
    }


@app.get("/api/graph/project/{pid}")
def api_graph_project(pid: str, request: Request, role: Optional[str] = None, days: int = 30):
    role_val, user_id, dept_id = _resolve_role(role, request)
    project = query_df(DB_PATH, "SELECT * FROM projects WHERE project_id = ?", [pid])
    project = _filter_projects_for_role(project, role_val, user_id, dept_id)
    if project.empty:
        return {
            "project_id": pid,
            "days": max(7, min(days, 120)),
            "generated_at": _now(),
            "nodes": [],
            "edges": [],
            "paths": [],
            "timeline": [],
            "metrics": {},
            "summary": ["project not found or access denied"],
        }
    return build_project_graph_payload(DB_PATH, pid, days=days)


@app.post("/api/graph/project/{pid}/tasks/auto")
def api_graph_project_auto_tasks(
    pid: str,
    request: Request,
    payload: Optional[dict] = Body(default=None),
    role: Optional[str] = None,
):
    role_val, user_id, dept_id = _resolve_role(role, request)

    project = query_df(DB_PATH, "SELECT * FROM projects WHERE project_id = ?", [pid])
    project = _filter_projects_for_role(project, role_val, user_id, dept_id)
    if project.empty:
        raise HTTPException(status_code=404, detail="project not found")

    body = payload or {}
    limit = max(1, min(int(body.get("limit", 5)), 20))
    assignee_role = str(body.get("assignee_role", "owner")).strip() or "owner"
    assignee_id = str(body.get("assignee_id", "")).strip()
    owner_role = str(body.get("owner_role", role_val)).strip() or role_val

    graph_payload = build_project_graph_payload(DB_PATH, pid, days=30)
    paths = graph_payload.get("paths") or []
    if not isinstance(paths, list):
        paths = []
    target_paths = [p for p in paths if isinstance(p, dict) and str(p.get("expense_id", "")).strip()]
    target_paths = target_paths[:limit]

    if not target_paths:
        return {"ok": True, "created": 0, "skipped": 0, "cases": [], "message": "no actionable graph paths"}

    conn = connect(DB_PATH)
    created_cases = []
    skipped_rows = []
    for path in target_paths:
        expense_id = str(path.get("expense_id", "")).strip()
        if not expense_id:
            continue

        # Avoid duplicate open cases for same expense.
        exists = conn.execute(
            "SELECT case_id, status FROM audit_case WHERE project_id = ? AND expense_id = ? AND status != 'closed' ORDER BY created_at DESC LIMIT 1",
            (pid, expense_id),
        ).fetchone()
        if exists:
            skipped_rows.append({"expense_id": expense_id, "reason": f"existing open case {exists[0]}"})
            continue

        severity = str(path.get("severity", "warn")).lower()
        score = _safe_float(path.get("severity_score", 0))
        priority = "high" if (severity == "err" or score >= 5.0) else "normal"
        stage = "rectification"
        status = "in_review"
        sla_due = calc_sla_due(stage, APP_CONFIG, project_id=pid)
        reason = str(path.get("reason", "")).strip()
        route = " -> ".join(path.get("path", [])) if isinstance(path.get("path"), list) else ""
        summary = f"图谱异常链路自动整改：{reason or '需补证并复核'}"
        note = f"来源: 知识图谱自动任务; 链路: {route}"

        case_id = "CASEG" + datetime.now().strftime("%Y%m%d%H%M%S%f")
        create_case(
            conn,
            case_id,
            pid,
            expense_id,
            summary[:200],
            owner_role,
            status=status,
            stage=stage,
            assignee_role=assignee_role,
            assignee_id=assignee_id,
            sla_due=sla_due,
            priority=priority,
        )
        add_log(conn, "LOG" + datetime.now().strftime("%Y%m%d%H%M%S%f"), case_id, "graph_auto_task", note[:400], owner_role)
        created_cases.append(
            {
                "case_id": case_id,
                "project_id": pid,
                "expense_id": expense_id,
                "priority": priority,
                "stage": stage,
                "status": status,
                "summary": summary[:200],
                "sla_due": sla_due,
            }
        )

    conn.close()
    if created_cases:
        _sync_all_data(run_ai=False)
    _record_action(
        actor_role=owner_role,
        action="graph_auto_tasks",
        target_type="project",
        target_id=pid,
        note=f"graph auto tasks created {len(created_cases)}",
        after_snapshot={"created": created_cases, "skipped": skipped_rows},
    )
    return {
        "ok": True,
        "created": len(created_cases),
        "skipped": len(skipped_rows),
        "cases": created_cases,
        "skipped_rows": skipped_rows,
    }


@app.get("/api/meta/options")
def api_meta_options():
    wf_profiles = APP_CONFIG.get("workflow_profiles", {}).get("profiles", {})
    workflow_options = []
    if isinstance(wf_profiles, dict):
        for key, row in wf_profiles.items():
            label = str((row or {}).get("label", FUND_PROFILE_LABELS.get(key, key)))
            workflow_options.append({"value": str(key), "label": label})

    return {
        "project_types": [{"value": k, "label": v} for k, v in PROJECT_TYPE_LABELS.items()],
        "project_status": [{"value": k, "label": v} for k, v in PROJECT_STATUS_LABELS.items()],
        "cost_categories": [{"value": k, "label": v} for k, v in COST_CATEGORY_LABELS.items()],
        "pay_methods": [{"value": k, "label": v} for k, v in PAY_METHOD_LABELS.items()],
        "expense_status": [{"value": k, "label": v} for k, v in EXPENSE_STATUS_LABELS.items()],
        "audit_stages": [{"value": k, "label": v} for k, v in STAGE_LABELS.items()],
        "audit_priority": [{"value": k, "label": v} for k, v in PRIORITY_LABELS.items()],
        "voucher_types": [{"value": k, "label": v} for k, v in VOUCHER_TYPE_LABELS.items()],
        "process_event_types": [{"value": k, "label": PROCESS_EVENT_LABELS.get(k, k)} for k in PROCESS_EVENT_ORDER],
        "workflow_profiles": workflow_options,
        "roles": [
            {"value": "auditor", "label": "auditor"},
            {"value": "dean", "label": "dean"},
            {"value": "owner", "label": "owner"},
        ],
    }


@app.get("/api/workflow/plan/{project_id}")
def api_workflow_plan(project_id: str, profile_id: Optional[str] = None, project_type: Optional[str] = None):
    plan = _build_project_workflow_plan(
        project_id,
        APP_CONFIG,
        profile_id=profile_id,
        project_type_override=project_type,
    )
    if not plan.get("exists", False):
        raise HTTPException(status_code=404, detail="project not found")
    return {"plan": plan}


@app.get("/api/workflow/evidence_check/{project_id}")
def api_workflow_evidence_check(project_id: str, profile_id: Optional[str] = None, project_type: Optional[str] = None):
    plan = _build_project_workflow_plan(
        project_id,
        APP_CONFIG,
        profile_id=profile_id,
        project_type_override=project_type,
    )
    if not plan.get("exists", False):
        raise HTTPException(status_code=404, detail="project not found")

    result = _workflow_evidence_check(project_id, plan)
    return {"plan": plan, "evidence_check": result}


@app.post("/api/projects")
def api_create_project(payload: dict):
    project = payload.get("project", {}) or {}
    budget_items = payload.get("budget_items", []) or []
    expenses = payload.get("expenses", []) or []

    project_name = str(project.get("project_name", "")).strip()
    leader_id = str(project.get("leader_id", "")).strip()
    if not project_name or not leader_id:
        raise HTTPException(status_code=400, detail="项目名称和负责人不能为空")

    pid = project.get("project_id") or "P" + datetime.now().strftime("%Y%m%d%H%M%S%f")
    row = {
        "project_id": pid,
        "project_name": project_name,
        "project_type": project.get("project_type", "research"),
        "dept_id": project.get("dept_id", ""),
        "leader_id": leader_id,
        "start_date": project.get("start_date", ""),
        "end_date": project.get("end_date", ""),
        "risk_level": "auto",
        "risk_score": None,
        "risk_reason": "",
        "ai_summary": "",
        "status": project.get("status", "ongoing"),
        "note": project.get("note", ""),
    }

    conn = connect(DB_PATH)
    insert_project(conn, row)

    budget_id = "B" + datetime.now().strftime("%Y%m%d%H%M%S%f")
    budget_amount = sum(_safe_float(b.get("approved_amount", 0)) for b in budget_items)
    bud_row = {
        "budget_id": budget_id,
        "project_id": pid,
        "base_budget_total": budget_amount,
        "adjustment_ratio": 0,
        "adjust_budget": 0,
        "approved_budget_total": budget_amount,
        "approval_date": datetime.now().strftime("%Y-%m-%d"),
        "adjust_reason": "",
        "adjust_date": "",
    }
    insert_budget_total(conn, bud_row)

    budget_item_rows = []
    for idx, b in enumerate(budget_items):
        cat = _normalize_code(b.get("cost_category", "manual"), COST_CATEGORY_LABELS)
        amt = _safe_float(b.get("approved_amount", 0))
        b_item_id = "BI" + datetime.now().strftime("%Y%m%d%H%M%S%f") + str(idx)
        b_row = {
            "budget_item_id": b_item_id,
            "budget_id": budget_id,
            "cost_category": cat,
            "base_amount": amt,
            "approved_amount": amt,
            "calc_formula": "手工录入",
            "data_source": "手工录入",
        }
        insert_budget_item(conn, b_row)
        budget_item_rows.append(b_row)

    expense_rows = []
    budget_item_map = {b["cost_category"]: b["budget_item_id"] for b in budget_item_rows}
    for idx, e in enumerate(expenses):
        amount = _safe_float(e.get("amount", 0))
        if amount <= 0:
            continue
        cat = _normalize_code(e.get("cost_category", "manual"), COST_CATEGORY_LABELS)
        exp_row = {
            "expense_id": "E" + datetime.now().strftime("%Y%m%d%H%M%S%f") + str(idx),
            "project_id": pid,
            "cost_category": cat,
            "amount": amount,
            "expense_date": e.get("expense_date", datetime.now().strftime("%Y-%m-%d")),
            "payee": e.get("payee", "手工"),
            "pay_method": _normalize_code(e.get("pay_method", "manual"), PAY_METHOD_LABELS),
            "budget_item_id": budget_item_map.get(cat, "manual"),
            "status": _normalize_code(e.get("status", "valid"), EXPENSE_STATUS_LABELS),
            "change_doc_id": "",
        }
        insert_expense_detail(conn, exp_row)
        expense_rows.append(exp_row)

    conn.close()

    _sync_all_data(run_ai=False)
    _record_action(
        actor_role="owner",
        action="create_project",
        target_type="project",
        target_id=pid,
        note="创建项目并初始化预算",
        after_snapshot={"project": row, "budget_total": bud_row},
    )
    return {"project_id": pid}


def _project_exists(conn, pid: str) -> bool:
    row = conn.execute("SELECT 1 FROM projects WHERE project_id = ? LIMIT 1", (pid,)).fetchone()
    return bool(row)


def _project_budget_item_map(conn, pid: str) -> dict:
    rows = conn.execute(
        """
        SELECT bi.cost_category, bi.budget_item_id
        FROM budget_item bi
        WHERE bi.budget_id IN (
            SELECT budget_id FROM budget_total WHERE project_id = ?
        )
        """,
        (pid,),
    ).fetchall()
    out = {}
    for cost_category, budget_item_id in rows:
        if cost_category not in out:
            out[str(cost_category)] = str(budget_item_id)
    return out


@app.patch("/api/projects/{pid}")
def api_update_project(pid: str, payload: dict):
    project_patch = payload.get("project", payload) or {}
    if not isinstance(project_patch, dict):
        raise HTTPException(status_code=400, detail="project payload must be an object")

    allowed_fields = {
        "project_name",
        "project_type",
        "dept_id",
        "leader_id",
        "start_date",
        "end_date",
        "status",
        "note",
    }
    updates = {}
    for key, value in project_patch.items():
        if key not in allowed_fields:
            continue
        if key == "project_type":
            updates[key] = _normalize_code(value or "research", PROJECT_TYPE_LABELS)
        elif key == "status":
            updates[key] = _normalize_code(value or "ongoing", PROJECT_STATUS_LABELS)
        else:
            updates[key] = str(value or "").strip()

    if not updates:
        return {"ok": True, "project_id": pid, "updated_fields": []}

    if "project_name" in updates and not updates["project_name"]:
        raise HTTPException(status_code=400, detail="project_name cannot be empty")
    if "leader_id" in updates and not updates["leader_id"]:
        raise HTTPException(status_code=400, detail="leader_id cannot be empty")

    conn = connect(DB_PATH)
    if not _project_exists(conn, pid):
        conn.close()
        raise HTTPException(status_code=404, detail="project not found")

    before_row = query_df(DB_PATH, "SELECT * FROM projects WHERE project_id = ?", [pid])
    before_snapshot = before_row.iloc[0].to_dict() if not before_row.empty else {}
    set_clause = ", ".join([f"{field} = ?" for field in updates.keys()])
    params = list(updates.values()) + [pid]
    conn.execute(f"UPDATE projects SET {set_clause} WHERE project_id = ?", params)
    conn.commit()
    conn.close()

    _sync_all_data(run_ai=False)
    after_row = query_df(DB_PATH, "SELECT * FROM projects WHERE project_id = ?", [pid])
    after_snapshot = after_row.iloc[0].to_dict() if not after_row.empty else {}
    _record_action(
        actor_role="owner",
        action="update_project",
        target_type="project",
        target_id=pid,
        note=f"更新字段: {','.join(updates.keys())}",
        before_snapshot=before_snapshot,
        after_snapshot=after_snapshot,
    )
    return {"ok": True, "project_id": pid, "updated_fields": list(updates.keys())}


@app.post("/api/projects/{pid}/expenses")
def api_append_expenses(pid: str, payload: dict):
    raw_expenses = payload.get("expenses")
    if raw_expenses is None:
        one = payload.get("expense")
        if isinstance(one, dict):
            raw_expenses = [one]
        elif isinstance(payload, dict) and "cost_category" in payload:
            raw_expenses = [payload]
        else:
            raw_expenses = []

    if not isinstance(raw_expenses, list):
        raise HTTPException(status_code=400, detail="expenses must be a list")

    submitted_role = str(payload.get("submitted_role", "owner")).strip() or "owner"
    if submitted_role not in ROLE_LEVEL_SCORE:
        submitted_role = "owner"
    submitted_by = str(payload.get("submitted_by", "")).strip()
    policy_ref = _load_policy_reference()

    conn = connect(DB_PATH)
    if not _project_exists(conn, pid):
        conn.close()
        raise HTTPException(status_code=404, detail="project not found")

    budget_item_map = _project_budget_item_map(conn, pid)
    inserted_ids = []
    compliance_items = []
    approval_note_rows = []
    for idx, e in enumerate(raw_expenses):
        if not isinstance(e, dict):
            continue
        amount = _safe_float(e.get("amount", 0))
        if amount <= 0:
            continue

        cost_category = _normalize_code(e.get("cost_category", "manual"), COST_CATEGORY_LABELS)
        expense_id = str(e.get("expense_id") or ("E" + datetime.now().strftime("%Y%m%d%H%M%S%f") + str(idx)))
        exp_row = {
            "expense_id": expense_id,
            "project_id": pid,
            "cost_category": cost_category,
            "amount": amount,
            "expense_date": str(e.get("expense_date") or datetime.now().strftime("%Y-%m-%d")),
            "payee": str(e.get("payee") or "杩藉姞褰曞叆"),
            "pay_method": _normalize_code(e.get("pay_method", "manual"), PAY_METHOD_LABELS),
            "budget_item_id": str(e.get("budget_item_id") or budget_item_map.get(cost_category, "manual")),
            "status": _normalize_code(e.get("status", "valid"), EXPENSE_STATUS_LABELS),
            "change_doc_id": str(e.get("change_doc_id") or ""),
        }
        insert_expense_detail(conn, exp_row)
        inserted_ids.append(expense_id)
        _append_chain_event(
            conn,
            expense_id=expense_id,
            project_id=pid,
            source="expense_append",
            payload={
                "amount": amount,
                "cost_category": cost_category,
                "expense_date": exp_row["expense_date"],
                "payee": exp_row["payee"],
                "pay_method": exp_row["pay_method"],
                "status": exp_row["status"],
            },
            actor_role=submitted_role,
        )

        required_role, required_label = _required_approval_role(amount, policy_ref)
        submitted_lv = ROLE_LEVEL_SCORE.get(submitted_role, 1)
        required_lv = ROLE_LEVEL_SCORE.get(required_role, 1)
        status = "pass" if submitted_lv >= required_lv else "upgrade_required"
        compliance_items.append(
            {
                "expense_id": expense_id,
                "amount": round(amount, 2),
                "submitted_role": submitted_role,
                "required_role": required_role,
                "required_role_label": required_label,
                "status": status,
            }
        )
        if status == "upgrade_required":
            approval_note_rows.append(
                {
                    "note_id": "N" + datetime.now().strftime("%Y%m%d%H%M%S%f") + str(idx),
                    "project_id": pid,
                    "stage": "approval",
                    "decision": "need_upgrade",
                    "note": (
                        f"支出 {expense_id} 金额 {amount:.2f} 元，按分级审批规则需 {required_label}。"
                        f"当前提交角色：{ROLE_TEXT.get(submitted_role, submitted_role)}。"
                    ),
                    "actor_id": submitted_by,
                    "actor_role": submitted_role,
                    "created_at": _now(),
                }
            )

    if approval_note_rows:
        upsert_table(conn, "project_approval_note", pd.DataFrame(approval_note_rows), key_cols=["note_id"])
    conn.commit()
    conn.close()

    if not inserted_ids:
        return {"ok": False, "inserted": 0, "expense_ids": [], "compliance": {"items": []}}

    _sync_all_data(run_ai=False)
    flagged_count = sum(1 for item in compliance_items if item.get("status") == "upgrade_required")
    _record_action(
        actor_role=submitted_role,
        action="append_expense",
        target_type="project",
        target_id=pid,
        note=f"追加支出 {len(inserted_ids)} 条",
        after_snapshot={
            "expense_ids": inserted_ids,
            "approval_upgrade_required": flagged_count,
        },
    )
    return {
        "ok": True,
        "inserted": len(inserted_ids),
        "expense_ids": inserted_ids,
        "compliance": {
            "submitted_role": submitted_role,
            "flagged_count": flagged_count,
            "items": compliance_items,
        },
    }


@app.post("/api/projects/{pid}/budget-adjustments")
def api_project_budget_adjustment(pid: str, payload: dict):
    delta_budget = _safe_float(payload.get("delta_budget", 0))
    ratio = payload.get("adjustment_ratio")
    if ratio is not None:
        try:
            ratio = float(ratio)
        except Exception:
            ratio = None
    reason = str(payload.get("adjust_reason", "")).strip()
    approval_note = str(payload.get("approval_note", "")).strip()
    approved_by = str(payload.get("approved_by", "")).strip()
    approved_role = str(payload.get("approved_role", "auditor")).strip() or "auditor"
    item_adjustments = payload.get("item_adjustments", [])

    conn = connect(DB_PATH)
    if not _project_exists(conn, pid):
        conn.close()
        raise HTTPException(status_code=404, detail="project not found")

    bud_df = query_df(DB_PATH, "SELECT * FROM budget_total WHERE project_id = ? ORDER BY approval_date DESC, budget_id DESC", [pid])
    if bud_df.empty:
        conn.close()
        raise HTTPException(status_code=400, detail="budget_total not found for project")

    target = bud_df.iloc[0].to_dict()
    budget_id = str(target.get("budget_id", ""))
    base_budget = _safe_float(target.get("base_budget_total", 0))
    prev_approved = _safe_float(target.get("approved_budget_total", 0))

    if ratio is not None:
        delta_budget = round(prev_approved * ratio, 2)
    if delta_budget == 0 and ratio is None:
        conn.close()
        raise HTTPException(status_code=400, detail="delta_budget or adjustment_ratio is required")

    new_approved = max(0.0, round(prev_approved + delta_budget, 2))
    adjust_budget = round(new_approved - base_budget, 2)
    adjustment_ratio = round(adjust_budget / base_budget, 6) if base_budget > 0 else 0.0
    adjust_date = _now().split(" ")[0]

    conn.execute(
        """
        UPDATE budget_total
        SET adjustment_ratio = ?, adjust_budget = ?, approved_budget_total = ?, adjust_reason = ?, adjust_date = ?
        WHERE budget_id = ?
        """,
        (adjustment_ratio, adjust_budget, new_approved, reason, adjust_date, budget_id),
    )

    item_df = query_df(DB_PATH, "SELECT budget_item_id, cost_category, approved_amount FROM budget_item WHERE budget_id = ?", [budget_id])
    if not item_df.empty:
        if isinstance(item_adjustments, list) and item_adjustments:
            by_cat = {}
            for adj in item_adjustments:
                if not isinstance(adj, dict):
                    continue
                cat = _normalize_code(adj.get("cost_category", ""), COST_CATEGORY_LABELS)
                by_cat[str(cat)] = by_cat.get(str(cat), 0.0) + _safe_float(adj.get("delta_amount", 0))
            for _, row in item_df.iterrows():
                cat = str(row.get("cost_category", ""))
                if cat not in by_cat:
                    continue
                cur_amount = _safe_float(row.get("approved_amount", 0))
                new_amount = max(0.0, round(cur_amount + by_cat.get(cat, 0.0), 2))
                conn.execute(
                    "UPDATE budget_item SET approved_amount = ? WHERE budget_item_id = ?",
                    (new_amount, row.get("budget_item_id")),
                )
        else:
            # Proportional fallback so total/detail stay roughly consistent in demo mode.
            total_item_amount = float(item_df["approved_amount"].fillna(0).sum())
            count = len(item_df)
            for _, row in item_df.iterrows():
                cur_amount = _safe_float(row.get("approved_amount", 0))
                share = (cur_amount / total_item_amount) if total_item_amount > 0 else (1.0 / max(count, 1))
                new_amount = max(0.0, round(cur_amount + delta_budget * share, 2))
                conn.execute(
                    "UPDATE budget_item SET approved_amount = ? WHERE budget_item_id = ?",
                    (new_amount, row.get("budget_item_id")),
                )

    hist_row = {
        "adjust_id": "ADJ" + datetime.now().strftime("%Y%m%d%H%M%S%f"),
        "project_id": pid,
        "budget_id": budget_id,
        "prev_approved_budget": prev_approved,
        "delta_budget": delta_budget,
        "new_approved_budget": new_approved,
        "adjustment_ratio": adjustment_ratio,
        "adjust_reason": reason,
        "approval_note": approval_note,
        "approved_by": approved_by,
        "approved_role": approved_role,
        "created_at": _now(),
    }
    upsert_table(conn, "budget_adjustment_history", pd.DataFrame([hist_row]), key_cols=["adjust_id"])
    conn.commit()
    conn.close()

    _sync_all_data(run_ai=False)
    _record_action(
        actor_role=approved_role,
        action="budget_adjustment",
        target_type="project",
        target_id=pid,
        note=f"预算调整 {delta_budget:+.2f}",
        before_snapshot={"approved_budget_total": prev_approved},
        after_snapshot={"approved_budget_total": new_approved},
    )
    return {"ok": True, "adjustment": hist_row}


@app.post("/api/projects/{pid}/approval-notes")
def api_project_approval_note(pid: str, payload: dict):
    stage = str(payload.get("stage", "approval")).strip() or "approval"
    decision = str(payload.get("decision", "comment")).strip() or "comment"
    note = str(payload.get("note", "")).strip()
    actor_id = str(payload.get("actor_id", "")).strip()
    actor_role = str(payload.get("actor_role", "auditor")).strip() or "auditor"
    if not note:
        raise HTTPException(status_code=400, detail="note is required")

    conn = connect(DB_PATH)
    if not _project_exists(conn, pid):
        conn.close()
        raise HTTPException(status_code=404, detail="project not found")

    row = {
        "note_id": "N" + datetime.now().strftime("%Y%m%d%H%M%S%f"),
        "project_id": pid,
        "stage": stage,
        "decision": decision,
        "note": note,
        "actor_id": actor_id,
        "actor_role": actor_role,
        "created_at": _now(),
    }
    upsert_table(conn, "project_approval_note", pd.DataFrame([row]), key_cols=["note_id"])
    conn.commit()
    conn.close()
    _sync_all_data(run_ai=False)

    _record_action(
        actor_role=actor_role,
        action="approval_note",
        target_type="project",
        target_id=pid,
        note=f"{stage}/{decision}",
        after_snapshot=row,
    )
    return {"ok": True, "note": row}


def _project_rule_checks(pid: str, role_val: str = "auditor") -> dict:
    policy_ref = _load_policy_reference()
    expense_rules = policy_ref.get("expense_rules", []) if isinstance(policy_ref, dict) else []
    rule_by_cat: dict[str, dict] = {}
    for item in expense_rules:
        if not isinstance(item, dict):
            continue
        key = str(item.get("cost_category", "")).strip()
        if key:
            rule_by_cat[key] = item

    exp_df = query_df(DB_PATH, "SELECT expense_id, cost_category, amount, expense_date, payee, status FROM expense_detail WHERE project_id = ?", [pid])
    if exp_df.empty:
        return {"summary": {"total": 0, "red": 0, "yellow": 0, "pass": 0}, "rows": []}

    expense_ids = exp_df["expense_id"].astype(str).tolist()
    placeholders = ",".join(["?"] * len(expense_ids))
    voucher_df = query_df(DB_PATH, f"SELECT expense_id FROM voucher WHERE expense_id IN ({placeholders})", expense_ids)
    mm_df = query_df(DB_PATH, f"SELECT expense_id FROM multimodal_evidence WHERE expense_id IN ({placeholders})", expense_ids)
    note_df = query_df(DB_PATH, "SELECT note FROM project_approval_note WHERE project_id = ?", [pid])

    voucher_set = set(voucher_df["expense_id"].astype(str).tolist()) if not voucher_df.empty else set()
    mm_set = set(mm_df["expense_id"].astype(str).tolist()) if not mm_df.empty else set()
    note_text = " ".join(note_df["note"].astype(str).tolist()) if not note_df.empty else ""

    risk_cfg = APP_CONFIG.get("risk_thresholds", {})
    budget_cfg = risk_cfg.get("budget_deviation", {})
    sigma_cfg = risk_cfg.get("dynamic_sigma", {})
    dev_yellow = float(budget_cfg.get("yellow_ratio", 0.15))
    dev_red = float(budget_cfg.get("red_ratio", 0.30))
    equipment_overrun = float(budget_cfg.get("equipment_overrun_red_ratio", 0.10))
    sigma_yellow = float(sigma_cfg.get("yellow_sigma", 2.0))
    sigma_red = float(sigma_cfg.get("red_sigma", 3.0))

    valid_df = exp_df[exp_df["status"].astype(str) == "valid"].copy() if "status" in exp_df.columns else exp_df.copy()
    total_valid_spend = _safe_float(valid_df["amount"].fillna(0).sum()) if not valid_df.empty else 0.0

    budget_total_df = query_df(DB_PATH, "SELECT approved_budget_total FROM budget_total WHERE project_id = ?", [pid])
    total_budget = _safe_float(budget_total_df["approved_budget_total"].fillna(0).sum()) if not budget_total_df.empty else 0.0
    overall_dev_ratio = abs(total_valid_spend - total_budget) / total_budget if total_budget > 0 else 0.0

    item_budget_df = query_df(
        DB_PATH,
        """
        SELECT bi.cost_category, bi.approved_amount
        FROM budget_item bi
        WHERE bi.budget_id IN (SELECT budget_id FROM budget_total WHERE project_id = ?)
        """,
        [pid],
    )
    cat_budget = (
        item_budget_df.groupby("cost_category")["approved_amount"].sum().to_dict()
        if not item_budget_df.empty and "cost_category" in item_budget_df.columns
        else {}
    )
    cat_spend = (
        valid_df.groupby("cost_category")["amount"].sum().to_dict()
        if not valid_df.empty and "cost_category" in valid_df.columns
        else {}
    )
    equipment_ratio = 0.0
    if _safe_float(cat_budget.get("equipment", 0)) > 0:
        equipment_ratio = _safe_float(cat_spend.get("equipment", 0)) / _safe_float(cat_budget.get("equipment", 0))

    exec_overall_df = query_df(
        DB_PATH,
        "SELECT anomaly_reason FROM execution_rate WHERE project_id = ? AND cost_category = 'overall' ORDER BY stat_id DESC LIMIT 1",
        [pid],
    )
    overall_anomaly = ""
    if not exec_overall_df.empty:
        overall_anomaly = str(exec_overall_df.iloc[0].get("anomaly_reason", "") or "")
    anomaly_tokens = {s.strip() for s in re.split(r"[;,|]+", overall_anomaly) if s.strip()}

    month_red: set[str] = set()
    month_yellow: set[str] = set()
    monthly_stats = {"mean": 0.0, "std": 0.0, "red_threshold": 0.0, "yellow_threshold": 0.0}
    if not valid_df.empty and "expense_date" in valid_df.columns:
        monthly = valid_df.copy()
        monthly["month"] = monthly["expense_date"].astype(str).str.slice(0, 7)
        monthly = monthly[monthly["month"].str.len() == 7]
        monthly_sum = monthly.groupby("month")["amount"].sum()
        if len(monthly_sum) >= 3:
            mean_val = float(monthly_sum.mean())
            std_val = float(monthly_sum.std(ddof=0))
            yellow_th = mean_val + sigma_yellow * std_val
            red_th = mean_val + sigma_red * std_val
            monthly_stats = {
                "mean": round(mean_val, 4),
                "std": round(std_val, 4),
                "yellow_threshold": round(yellow_th, 4),
                "red_threshold": round(red_th, 4),
            }
            if std_val > 0:
                month_red = set(monthly_sum[monthly_sum > red_th].index.astype(str).tolist())
                month_yellow = set(monthly_sum[(monthly_sum > yellow_th) & (monthly_sum <= red_th)].index.astype(str).tolist())

    project_flags = []
    if overall_dev_ratio >= dev_red:
        project_flags.append(
            {
                "rule_id": "R_BUDGET_DEVIATION_RED",
                "severity": "red",
                "message": "overall_budget_deviation_red",
                "value": round(overall_dev_ratio, 4),
                "threshold": dev_red,
            }
        )
    elif overall_dev_ratio >= dev_yellow:
        project_flags.append(
            {
                "rule_id": "R_BUDGET_DEVIATION_YELLOW",
                "severity": "yellow",
                "message": "overall_budget_deviation_yellow",
                "value": round(overall_dev_ratio, 4),
                "threshold": dev_yellow,
            }
        )
    if equipment_ratio > (1.0 + equipment_overrun):
        project_flags.append(
            {
                "rule_id": "R_EQUIPMENT_OVERRUN_RED",
                "severity": "red",
                "message": "equipment_overrun_red",
                "value": round(equipment_ratio, 4),
                "threshold": round(1.0 + equipment_overrun, 4),
            }
        )
    if "late_stage_lagging" in anomaly_tokens:
        project_flags.append({"rule_id": "R_EXEC_LATE_LAG", "severity": "red", "message": "late_stage_lagging"})
    if "early_spending_spike" in anomaly_tokens:
        project_flags.append({"rule_id": "R_EXEC_EARLY_SPIKE", "severity": "red", "message": "early_spending_spike"})
    if "progress_execution_gap" in anomaly_tokens:
        project_flags.append({"rule_id": "R_EXEC_GAP", "severity": "yellow", "message": "progress_execution_gap"})
    if month_red:
        project_flags.append(
            {
                "rule_id": "R_DYNAMIC_SIGMA_RED",
                "severity": "red",
                "message": "monthly_spend_spike_3sigma",
                "months": sorted(list(month_red)),
                "stats": monthly_stats,
            }
        )
    elif month_yellow:
        project_flags.append(
            {
                "rule_id": "R_DYNAMIC_SIGMA_YELLOW",
                "severity": "yellow",
                "message": "monthly_spend_spike_2sigma",
                "months": sorted(list(month_yellow)),
                "stats": monthly_stats,
            }
        )

    rows = []
    red = 0
    yellow = 0
    passed = 0
    for _, r in exp_df.iterrows():
        eid = str(r.get("expense_id", ""))
        cat = str(r.get("cost_category", ""))
        amount = _safe_float(r.get("amount", 0))
        issues: list[str] = []
        level = "pass"

        req_role, req_label = _required_approval_role(amount, policy_ref)
        if ROLE_LEVEL_SCORE.get(req_role, 1) > 1:
            if eid not in note_text:
                issues.append(f"missing_approval_note(required:{req_label})")
                level = "red"

        if eid not in voucher_set:
            issues.append("missing_voucher")
            if level != "red":
                level = "yellow"

        if cat in ("equipment", "travel", "meeting", "manual") and eid not in mm_set:
            issues.append("missing_multimodal")
            if level == "pass":
                level = "yellow"

        if overall_dev_ratio >= dev_red:
            issues.append(f"overall_budget_deviation>={dev_red:.0%}")
            level = _upgrade_level(level, "red")
        elif overall_dev_ratio >= dev_yellow:
            issues.append(f"overall_budget_deviation>={dev_yellow:.0%}")
            level = _upgrade_level(level, "yellow")

        if cat == "equipment" and equipment_ratio > (1.0 + equipment_overrun):
            issues.append(f"equipment_execution>{(1.0 + equipment_overrun):.0%}")
            level = _upgrade_level(level, "red")

        if "late_stage_lagging" in anomaly_tokens:
            issues.append("late_stage_lagging")
            level = _upgrade_level(level, "red")
        if "early_spending_spike" in anomaly_tokens:
            issues.append("early_spending_spike")
            level = _upgrade_level(level, "red")
        if "progress_execution_gap" in anomaly_tokens:
            issues.append("progress_execution_gap")
            level = _upgrade_level(level, "yellow")

        expense_month = str(r.get("expense_date", "") or "")[:7]
        if expense_month and expense_month in month_red:
            issues.append("monthly_spend_spike_3sigma")
            level = _upgrade_level(level, "red")
        elif expense_month and expense_month in month_yellow:
            issues.append("monthly_spend_spike_2sigma")
            level = _upgrade_level(level, "yellow")

        if issues:
            issues = list(dict.fromkeys(issues))

        cat_rule = rule_by_cat.get(cat, {})
        focus = str(cat_rule.get("audit_focus", "")).strip()
        redline = str(cat_rule.get("redline", "")).strip()
        cat_label = str(cat_rule.get("cost_category_label", COST_CATEGORY_LABELS.get(cat, cat or "--")))

        if level == "red":
            red += 1
        elif level == "yellow":
            yellow += 1
        else:
            passed += 1

        rows.append(
            {
                "expense_id": eid,
                "cost_category": cat,
                "cost_category_label": cat_label,
                "amount": round(amount, 2),
                "status": str(r.get("status", "")),
                "required_approval": req_label,
                "rule_focus": focus,
                "rule_redline": redline,
                "level": level,
                "issues": issues,
                "budget_deviation_ratio": round(overall_dev_ratio, 4),
                "equipment_execution_ratio": round(equipment_ratio, 4) if cat == "equipment" else None,
            }
        )

    if role_val == "owner":
        # Owner sees concise issues only.
        for row in rows:
            row["rule_redline"] = ""
    return {
        "summary": {
            "total": int(len(rows)),
            "red": int(red),
            "yellow": int(yellow),
            "pass": int(passed),
        },
        "rows": rows,
        "project_flags": project_flags,
    }


@app.get("/api/projects/{pid}")
def api_project_detail(pid: str, request: Request, role: Optional[str] = None):
    df = query_df(DB_PATH, "SELECT * FROM projects WHERE project_id = ?", [pid])
    if df.empty:
        return {"project": {}}
    role_val, user_id, dept_id = _resolve_role(role, request)
    scoped = _filter_projects_for_role(df, role_val, user_id, dept_id)
    if scoped.empty:
        return {"project": {}}
    row = scoped.iloc[0].to_dict()
    row["project_type_label"] = PROJECT_TYPE_LABELS.get(str(row.get("project_type", "")), row.get("project_type", ""))
    row["status_label"] = PROJECT_STATUS_LABELS.get(str(row.get("status", "")), row.get("status", ""))
    row["risk_level_label"] = RISK_LEVEL_LABELS.get(str(row.get("risk_level", "")), row.get("risk_level", ""))
    return {"project": _mask_project_row(row, role_val)}


@app.get("/api/projects/{pid}/bundle")
def api_project_bundle(pid: str, request: Request, role: Optional[str] = None):
    role_val, user_id, dept_id = _resolve_role(role, request)
    project = query_df(DB_PATH, "SELECT * FROM projects WHERE project_id = ?", [pid])
    project = _filter_projects_for_role(project, role_val, user_id, dept_id)
    if project.empty:
        return {
            "project": [],
            "budget_total": [],
            "budget_item": [],
            "expense_detail": [],
            "execution_rate": [],
            "voucher": [],
            "multimodal": [],
            "ai_analysis": [],
            "governance": [],
            "audit_cases": [],
            "budget_adjustments": [],
            "approval_notes": [],
            "evidence_structured": [],
            "rule_hits": [],
            "process_events": [],
            "process_deadlines": _empty_process_scan_result(),
            "rule_checks": {"summary": {"total": 0, "red": 0, "yellow": 0, "pass": 0}, "rows": []},
        }

    budget_total = query_df(DB_PATH, "SELECT * FROM budget_total WHERE project_id = ?", [pid])
    budget_item = query_df(
        DB_PATH,
        "SELECT * FROM budget_item WHERE budget_id IN (SELECT budget_id FROM budget_total WHERE project_id = ?)",
        [pid],
    )
    expense_detail = query_df(DB_PATH, "SELECT * FROM expense_detail WHERE project_id = ?", [pid])
    execution_rate = query_df(DB_PATH, "SELECT * FROM execution_rate WHERE project_id = ?", [pid])
    voucher = query_df(
        DB_PATH,
        "SELECT * FROM voucher WHERE expense_id IN (SELECT expense_id FROM expense_detail WHERE project_id = ?)",
        [pid],
    )
    multimodal = query_df(
        DB_PATH,
        "SELECT * FROM multimodal_evidence WHERE expense_id IN (SELECT expense_id FROM expense_detail WHERE project_id = ?)",
        [pid],
    )
    ai_analysis = query_df(DB_PATH, "SELECT * FROM ai_analysis WHERE project_id = ?", [pid])
    governance = query_df(
        DB_PATH,
        "SELECT * FROM governance_decision WHERE project_id = ? ORDER BY created_at DESC LIMIT 1",
        [pid],
    )
    audit_cases = query_df(DB_PATH, "SELECT * FROM audit_case WHERE project_id = ? ORDER BY created_at DESC", [pid])
    budget_adjust = query_df(
        DB_PATH,
        "SELECT * FROM budget_adjustment_history WHERE project_id = ? ORDER BY created_at DESC",
        [pid],
    )
    approval_notes = query_df(
        DB_PATH,
        "SELECT * FROM project_approval_note WHERE project_id = ? ORDER BY created_at DESC",
        [pid],
    )
    evidence_structured = query_df(
        DB_PATH,
        "SELECT * FROM evidence_structured WHERE project_id = ? ORDER BY created_at DESC",
        [pid],
    )
    rule_hits = query_df(
        DB_PATH,
        "SELECT * FROM rule_hit_log WHERE project_id = ? ORDER BY created_at DESC LIMIT 50",
        [pid],
    )
    process_events = query_df(
        DB_PATH,
        "SELECT * FROM process_deadline_event WHERE project_id = ? ORDER BY event_time DESC, created_at DESC",
        [pid],
    )
    process_deadlines = _scan_process_deadlines(project_id=pid, create_tasks=False, actor_role=role_val)
    action_logs = query_df(
        DB_PATH,
        "SELECT * FROM action_log WHERE project_id = ? ORDER BY created_at DESC LIMIT 120",
        [pid],
    )

    project_rows = [_mask_project_row(r, role_val) for r in project.fillna("").to_dict(orient="records")]
    expense_rows = _mask_expense_rows(expense_detail.fillna("").to_dict(orient="records"), role_val)
    checks = _project_rule_checks(pid, role_val=role_val)
    if not process_events.empty:
        process_events = process_events.copy()
        process_events["event_type_label"] = process_events["event_type"].astype(str).apply(
            lambda x: PROCESS_EVENT_LABELS.get(x, x)
        )

    # Attach lightweight "impact" hints to structured evidence for UI:
    # evidence -> structured fields -> linked rules/indicators (demo explainability).
    if not evidence_structured.empty and "expense_id" in evidence_structured.columns:
        ev = evidence_structured.copy()
        exp_ids = [str(x) for x in ev["expense_id"].fillna("").astype(str).tolist() if str(x).strip()]
        hit_map: dict[str, list[str]] = {}
        if exp_ids:
            placeholders = ",".join(["?"] * len(exp_ids))
            hit_df = query_df(
                DB_PATH,
                f"SELECT expense_id, rule_id, severity FROM rule_hit_log WHERE project_id = ? AND expense_id IN ({placeholders}) ORDER BY created_at DESC",
                [pid, *exp_ids],
            )
            if not hit_df.empty:
                for _, r in hit_df.iterrows():
                    eid = str(r.get("expense_id", "")).strip()
                    rid = str(r.get("rule_id", "")).strip()
                    sev = str(r.get("severity", "")).strip().lower()
                    if not eid or not rid:
                        continue
                    label = f"{rid}({sev})" if sev else rid
                    hit_map.setdefault(eid, [])
                    if label not in hit_map[eid]:
                        hit_map[eid].append(label)

        def _impact_hint(row: dict) -> list[str]:
            hints = []
            et = str(row.get("evidence_type", "") or "").strip().lower()
            scene = str(row.get("scene_label", "") or "").strip()
            if et == "image" and scene:
                hints.append(f"场景识别:{scene}")
            pc = row.get("people_count", "")
            try:
                if pc not in ("", None) and int(pc) > 0:
                    hints.append(f"人数:{int(pc)}")
            except Exception:
                pass
            kw = str(row.get("keywords_json", "") or "").strip()
            if kw:
                hints.append("关键词")
            eid = str(row.get("expense_id", "")).strip()
            if eid and hit_map.get(eid):
                hints.append("关联规则:" + ",".join(hit_map.get(eid, [])[:4]))
            return hints[:5]

        impacts = []
        linked = []
        for _, r in ev.fillna("").to_dict(orient="records"):
            eid = str(r.get("expense_id", "")).strip()
            linked.append(",".join(hit_map.get(eid, [])[:6]) if eid else "")
            impacts.append(json.dumps(_impact_hint(r), ensure_ascii=False))
        evidence_structured = ev.copy()
        evidence_structured["linked_rule_hits"] = linked
        evidence_structured["impact_json"] = impacts
    return {
        "project": project_rows,
        "budget_total": budget_total.fillna("").to_dict(orient="records"),
        "budget_item": budget_item.fillna("").to_dict(orient="records"),
        "expense_detail": expense_rows,
        "execution_rate": execution_rate.fillna("").to_dict(orient="records"),
        "voucher": voucher.fillna("").to_dict(orient="records"),
        "multimodal": multimodal.fillna("").to_dict(orient="records"),
        "ai_analysis": ai_analysis.fillna("").to_dict(orient="records"),
        "governance": governance.fillna("").to_dict(orient="records"),
        "audit_cases": audit_cases.fillna("").to_dict(orient="records"),
        "budget_adjustments": budget_adjust.fillna("").to_dict(orient="records"),
        "approval_notes": approval_notes.fillna("").to_dict(orient="records"),
        "evidence_structured": evidence_structured.fillna("").to_dict(orient="records"),
        "rule_hits": rule_hits.fillna("").to_dict(orient="records"),
        "process_events": process_events.fillna("").to_dict(orient="records"),
        "action_logs": action_logs.fillna("").to_dict(orient="records"),
        "process_deadlines": process_deadlines,
        "rule_checks": checks,
    }


@app.get("/api/projects/{pid}/rule-checks")
def api_project_rule_checks(pid: str, request: Request, role: Optional[str] = None):
    role_val, user_id, dept_id = _resolve_role(role, request)
    project = query_df(DB_PATH, "SELECT * FROM projects WHERE project_id = ?", [pid])
    project = _filter_projects_for_role(project, role_val, user_id, dept_id)
    if project.empty:
        return {"summary": {"total": 0, "red": 0, "yellow": 0, "pass": 0}, "rows": []}
    return _project_rule_checks(pid, role_val=role_val)


@app.get("/api/projects/{pid}/report/pdf")
def api_project_report_pdf(pid: str, request: Request, role: Optional[str] = None):
    role_val, user_id, dept_id = _resolve_role(role, request)
    payload = _build_project_report_payload(pid, role_val=role_val, user_id=user_id, dept_id=dept_id)
    pdf_bytes = _build_project_pdf_report(payload)
    fname = f"{pid}_audit_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    headers = {"Content-Disposition": f'attachment; filename="{fname}"'}
    return StreamingResponse(io.BytesIO(pdf_bytes), media_type="application/pdf", headers=headers)


@app.delete("/api/projects/{pid}")
def api_delete_project(pid: str):
    conn = connect(DB_PATH)
    budget_ids = [row[0] for row in conn.execute("SELECT budget_id FROM budget_total WHERE project_id = ?", (pid,)).fetchall()]
    expense_ids = [row[0] for row in conn.execute("SELECT expense_id FROM expense_detail WHERE project_id = ?", (pid,)).fetchall()]
    case_ids = [row[0] for row in conn.execute("SELECT case_id FROM audit_case WHERE project_id = ?", (pid,)).fetchall()]
    if case_ids:
        conn.executemany("DELETE FROM audit_log WHERE case_id = ?", [(cid,) for cid in case_ids])
    if expense_ids:
        conn.executemany("DELETE FROM voucher WHERE expense_id = ?", [(eid,) for eid in expense_ids])
        conn.executemany("DELETE FROM multimodal_evidence WHERE expense_id = ?", [(eid,) for eid in expense_ids])
        conn.executemany("DELETE FROM audit_hash WHERE expense_id = ?", [(eid,) for eid in expense_ids])
        conn.executemany("DELETE FROM audit_chain_event WHERE expense_id = ?", [(eid,) for eid in expense_ids])
    if budget_ids:
        conn.executemany("DELETE FROM budget_item WHERE budget_id = ?", [(bid,) for bid in budget_ids])
    conn.execute("DELETE FROM expense_detail WHERE project_id = ?", (pid,))
    conn.execute("DELETE FROM execution_rate WHERE project_id = ?", (pid,))
    conn.execute("DELETE FROM audit_case WHERE project_id = ?", (pid,))
    conn.execute("DELETE FROM budget_total WHERE project_id = ?", (pid,))
    conn.execute("DELETE FROM budget_adjustment_history WHERE project_id = ?", (pid,))
    conn.execute("DELETE FROM project_approval_note WHERE project_id = ?", (pid,))
    conn.execute("DELETE FROM evidence_structured WHERE project_id = ?", (pid,))
    conn.execute("DELETE FROM rule_hit_log WHERE project_id = ?", (pid,))
    conn.execute("DELETE FROM projects WHERE project_id = ?", (pid,))
    conn.commit()
    conn.close()
    _sync_all_data(run_ai=False)
    _record_action(
        actor_role="auditor",
        action="delete_project",
        target_type="project",
        target_id=pid,
        note="删除项目及关联数据",
    )
    return {"deleted": True}


@app.get("/api/projects")
def api_projects(request: Request, search: Optional[str] = None, limit: int = 50, role: Optional[str] = None):
    limit = max(1, min(int(limit), 5000))
    df = query_df(
        DB_PATH,
        "SELECT project_id, project_name, leader_id, dept_id, risk_level, status, risk_score, risk_reason FROM projects ORDER BY rowid DESC",
    )
    role_val, user_id, dept_id = _resolve_role(role, request)
    df = _filter_projects_for_role(df, role_val, user_id, dept_id)
    if not df.empty and search:
        mask = df["project_name"].astype(str).str.contains(search) | df["leader_id"].astype(str).str.contains(search)
        df = df[mask]
    if not df.empty:
        df["risk_level"] = df["risk_level"].apply(lambda v: _map_value(v, RISK_LEVEL_LABELS))
        df["status"] = df["status"].apply(lambda v: _map_value(v, PROJECT_STATUS_LABELS))
    df = df.head(limit)
    rows = [_mask_project_row(r, role_val) for r in df.fillna("").to_dict(orient="records")]
    return {"projects": rows}


@app.get("/api/projects/{pid}/budget_overview")
def api_budget_overview(pid: str):
    budget_item = query_df(DB_PATH, "SELECT * FROM budget_item WHERE budget_id IN (SELECT budget_id FROM budget_total WHERE project_id = ?)", [pid])
    expense_detail = query_df(DB_PATH, "SELECT * FROM expense_detail WHERE project_id = ?", [pid])
    exec_rate = query_df(DB_PATH, "SELECT * FROM execution_rate WHERE project_id = ?", [pid])

    if budget_item.empty:
        return {"rows": []}

    budget_group = budget_item.groupby("cost_category")["approved_amount"].sum().reset_index()
    if not expense_detail.empty and "cost_category" in expense_detail.columns and "amount" in expense_detail.columns:
        expense_group = expense_detail.groupby("cost_category")["amount"].sum().reset_index()
    else:
        expense_group = pd.DataFrame(columns=["cost_category", "amount"])

    if not exec_rate.empty and "cost_category" in exec_rate.columns:
        if "execution_rate" not in exec_rate.columns:
            exec_rate["execution_rate"] = 0.0
        if "status" not in exec_rate.columns:
            exec_rate["status"] = "normal"
        exec_group = exec_rate[exec_rate["cost_category"] != "overall"][["cost_category", "execution_rate", "status"]]
    else:
        exec_group = pd.DataFrame(columns=["cost_category", "execution_rate", "status"])

    merged = budget_group.merge(expense_group, on="cost_category", how="left").merge(
        exec_group, on="cost_category", how="left"
    )
    merged = merged.fillna(0)
    rows = []
    for _, row in merged.iterrows():
        rows.append(
            {
                "item": COST_CATEGORY_LABELS.get(str(row["cost_category"]), row["cost_category"]),
                "budget": f"{row['approved_amount']:.2f}",
                "expense": f"{row['amount']:.2f}",
                "rate": f"{float(row.get('execution_rate', 0)) * 100:.1f}%",
                "status": EXEC_STATUS_LABELS.get(str(row.get("status", "")), row.get("status", "")),
            }
        )
    return {"rows": rows}


@app.post("/api/analysis/run")
def api_analysis_run():
    sync_info = _sync_all_data(run_ai=True)
    _record_action(
        actor_role="auditor",
        action="run_analysis",
        target_type="system",
        target_id="analysis",
        note="触发AI分析与全量同步",
        after_snapshot=sync_info,
    )
    return {"ok": True, **sync_info}


@app.post("/api/analysis/jobs/start")
def api_analysis_job_start(request: Request, payload: Optional[dict] = None):
    payload = payload or {}
    role_val, user_id, _ = _resolve_role(None, request)
    run_ai = bool(payload.get("run_ai", True))
    submitter = str(payload.get("submitter") or user_id or "").strip()
    result = _analysis_job_start(run_ai=run_ai, actor_role=role_val, submitter=submitter)
    return result


@app.get("/api/analysis/jobs")
def api_analysis_jobs(limit: int = 20):
    rows = _analysis_job_list(limit=limit)
    active = [r for r in rows if r.get("status") in ("queued", "running")]
    return {"jobs": rows, "active": active[:1]}


@app.get("/api/analysis/jobs/{job_id}")
def api_analysis_job_detail(job_id: str):
    row = _analysis_job_get(job_id)
    if not row:
        raise HTTPException(status_code=404, detail="analysis job not found")
    return {"job": row}


@app.post("/api/multimodal/upload")
def api_multimodal_upload(
    expense_id: str = Form(...),
    files: list[UploadFile] = File(...),
):
    if not expense_id:
        raise HTTPException(status_code=400, detail="expense_id 不能为空")
    uploads_dir = APP_CONFIG.get("output", {}).get("uploads_dir", "data/uploads")
    if not os.path.isabs(uploads_dir):
        uploads_dir = os.path.join(BASE_DIR, uploads_dir)
    out_dir = os.path.join(uploads_dir, expense_id)
    ensure_dir(out_dir)

    project_df = query_df(DB_PATH, "SELECT project_id FROM expense_detail WHERE expense_id = ? LIMIT 1", [expense_id])
    project_id = str(project_df.iloc[0].get("project_id", "")) if not project_df.empty else ""

    rows = []
    structured_rows = []
    for idx, f in enumerate(files):
        content = f.file.read()
        if not content:
            continue
        fname = f.filename or f"upload_{idx}"
        out_path = os.path.join(out_dir, fname)
        with open(out_path, "wb") as w:
            w.write(content)
        meta = extract_evidence(out_path)
        ai_summary = enrich_with_ai(out_path, meta.get("extracted_info", ""))
        feature_hash = hash_text(out_path + meta.get("extracted_info", ""))
        evidence_id = "MM" + datetime.now().strftime("%Y%m%d%H%M%S%f") + str(idx)
        rows.append(
            {
                "evidence_id": evidence_id,
                "expense_id": expense_id,
                "evidence_type": meta.get("evidence_type", "unknown"),
                "feature_hash": feature_hash,
                "extracted_info": meta.get("extracted_info", ""),
                "confidence": _safe_float(meta.get("confidence", 0.0)),
                "ai_summary": ai_summary,
            }
        )
        structured_rows.append(
            _derive_structured_evidence(
                evidence_id=evidence_id,
                expense_id=expense_id,
                project_id=project_id,
                evidence_type=meta.get("evidence_type", "unknown"),
                extracted_info=meta.get("extracted_info", ""),
                confidence=_safe_float(meta.get("confidence", 0.0)),
            )
        )

    if rows:
        conn = connect(DB_PATH)
        upsert_table(conn, "multimodal_evidence", pd.DataFrame(rows), key_cols=["evidence_id"])
        if structured_rows:
            upsert_table(conn, "evidence_structured", pd.DataFrame(structured_rows), key_cols=["structured_id"])
        _append_chain_event(
            conn,
            expense_id=expense_id,
            project_id=project_id,
            source="multimodal_upload",
            payload={
                "uploaded_count": len(rows),
                "structured_count": len(structured_rows),
                "evidence_ids": [str(r.get("evidence_id", "")) for r in rows],
            },
            actor_role="owner",
        )
        conn.commit()
        conn.close()
        _sync_all_data(run_ai=False)
        _record_action(
            actor_role="owner",
            action="upload_multimodal",
            target_type="expense",
            target_id=expense_id,
            note=f"上传多模态证据 {len(rows)} 条",
            after_snapshot={"structured_count": len(structured_rows)},
        )
    return {"count": len(rows), "structured_count": len(structured_rows)}


@app.post("/api/voucher/upload")
def api_voucher_upload(
    expense_id: str = Form(...),
    voucher_type: str = Form("upload"),
    amount: float = Form(0.0),
    issue_date: str = Form(""),
    files: list[UploadFile] = File(...),
):
    if not expense_id:
        raise HTTPException(status_code=400, detail="expense_id 不能为空")
    uploads_dir = APP_CONFIG.get("output", {}).get("uploads_dir", "data/uploads")
    if not os.path.isabs(uploads_dir):
        uploads_dir = os.path.join(BASE_DIR, uploads_dir)
    out_dir = os.path.join(uploads_dir, expense_id)
    ensure_dir(out_dir)

    rows = []
    ai_rows = []
    for idx, f in enumerate(files):
        content = f.file.read()
        if not content:
            continue
        fname = f.filename or f"voucher_{idx}"
        out_path = os.path.join(out_dir, fname)
        with open(out_path, "wb") as w:
            w.write(content)
        file_hash = hash_text(content.decode("latin1", errors="ignore"))
        voucher_id = "V" + datetime.now().strftime("%Y%m%d%H%M%S%f") + str(idx)
        rows.append(
            {
                "voucher_id": voucher_id,
                "expense_id": expense_id,
                "voucher_type": _normalize_code(voucher_type, VOUCHER_TYPE_LABELS),
                "file_hash": file_hash,
                "file_path": out_path,
                "issue_date": issue_date or datetime.now().strftime("%Y-%m-%d"),
                "amount": _safe_float(amount),
                "ai_raw": "",
                "ai_items": "",
                "ai_total": "",
                "ai_reasonable": "unknown",
                "ai_reason": "",
            }
        )

        # Optional: real invoice recognition (vision model). Only for image-like vouchers.
        ext = os.path.splitext(out_path)[1].lower()
        if ext in (".png", ".jpg", ".jpeg"):
            try:
                from multimodal_processor import analyze_invoice_image, parse_invoice_ai

                ai_raw = analyze_invoice_image(out_path).get("ai_raw", "")
                parsed = parse_invoice_ai(ai_raw)
                ai_rows.append(
                    {
                        "voucher_id": voucher_id,
                        "expense_id": expense_id,
                        "ai_raw": ai_raw,
                        "ai_items": parsed.get("ai_items", ""),
                        "ai_total": parsed.get("ai_total", ""),
                        "ai_reasonable": parsed.get("ai_reasonable", "unknown") or "unknown",
                        "ai_reason": parsed.get("ai_reason", ""),
                    }
                )
            except Exception:
                # Keep empty fields on any failure; demo must not break upload.
                pass

    if rows:
        conn = connect(DB_PATH)
        upsert_table(conn, "voucher", pd.DataFrame(rows), key_cols=["voucher_id"])
        if ai_rows:
            upsert_table(conn, "voucher", pd.DataFrame(ai_rows), key_cols=["voucher_id"])
        project_df = query_df(DB_PATH, "SELECT project_id FROM expense_detail WHERE expense_id = ? LIMIT 1", [expense_id])
        project_id = str(project_df.iloc[0].get("project_id", "")) if not project_df.empty else ""
        _append_chain_event(
            conn,
            expense_id=expense_id,
            project_id=project_id,
            source="voucher_upload",
            payload={
                "uploaded_count": len(rows),
                "voucher_ids": [str(r.get("voucher_id", "")) for r in rows],
                "voucher_type": _normalize_code(voucher_type, VOUCHER_TYPE_LABELS),
                "amount": _safe_float(amount),
                "issue_date": issue_date or datetime.now().strftime("%Y-%m-%d"),
            },
            actor_role="owner",
        )
        if ai_rows:
            _append_chain_event(
                conn,
                expense_id=expense_id,
                project_id=project_id,
                source="voucher_ai_extract",
                payload={"count": len(ai_rows)},
                actor_role="owner",
            )
        conn.commit()
        conn.close()
        _sync_all_data(run_ai=False)
        _record_action(
            actor_role="owner",
            action="upload_voucher",
            target_type="expense",
            target_id=expense_id,
            note=f"上传凭证 {len(rows)} 条",
        )
    return {"count": len(rows)}


@app.get("/api/action/logs")
def api_action_logs(limit: int = 20, project_id: Optional[str] = None):
    limit = max(1, min(int(limit), 500))
    pid = str(project_id or "").strip()
    if pid:
        df = query_df(DB_PATH, "SELECT * FROM action_log WHERE project_id = ? ORDER BY created_at DESC", [pid])
    else:
        df = query_df(DB_PATH, "SELECT * FROM action_log ORDER BY created_at DESC")
    if df.empty:
        return {"logs": []}
    df = df.head(limit)
    return {"logs": df.fillna("").to_dict(orient="records")}


@app.get("/api/data/tables")
def api_data_tables():
    tables = [{"name": name, "label": TABLE_LABELS.get(name, name)} for name in TABLE_LABELS.keys()]
    return {"tables": tables}


@app.get("/api/data/export")
def api_data_export(table: str):
    if table not in TABLE_LABELS:
        raise HTTPException(status_code=400, detail="未知表名")
    df = query_df(DB_PATH, f"SELECT * FROM {table}")
    buffer = io.BytesIO()
    df.to_csv(buffer, index=False, encoding="utf-8-sig")
    buffer.seek(0)
    headers = {"Content-Disposition": f"attachment; filename={table}.csv"}
    return StreamingResponse(buffer, media_type="text/csv", headers=headers)


@app.post("/api/data/import")
def api_data_import(table: str = Form(...), file: UploadFile = File(...)):
    if table not in TABLE_LABELS:
        raise HTTPException(status_code=400, detail="未知表名")
    df = _read_upload_csv(file)
    conn = connect(DB_PATH)
    replace_table(conn, table, df)
    conn.commit()
    conn.close()
    sync_info = _sync_all_data(run_ai=False)
    _record_action(
        actor_role="auditor",
        action="import_table",
        target_type="table",
        target_id=table,
        note=f"导入 {len(df)} 行",
        after_snapshot={"rows": int(len(df))},
    )
    return {"rows": int(len(df)), "sync": sync_info}


def _run_adapter_sync(adapter_name: str, retries: int = 2) -> dict:
    if adapter_name not in ADAPTER_GROUPS:
        raise HTTPException(status_code=400, detail=f"unknown adapter: {adapter_name}")
    retries = max(1, min(int(retries or 1), 5))

    cfg = load_config(CONFIG_PATH)
    all_sources = cfg.get("ingestion", {}).get("sources", [])
    selected_names = set(ADAPTER_GROUPS.get(adapter_name, []))
    selected_sources = []
    for src in all_sources:
        if src.get("name") not in selected_names:
            continue
        item = dict(src)
        path = str(item.get("path", ""))
        if path and not os.path.isabs(path):
            item["path"] = os.path.join(BASE_DIR, path)
        selected_sources.append(item)
    if not selected_sources:
        raise HTTPException(status_code=400, detail=f"no sources configured for {adapter_name}")

    cfg_patch = json.loads(json.dumps(cfg))
    cfg_patch.setdefault("ingestion", {})
    cfg_patch["ingestion"]["sources"] = selected_sources
    tmp_cfg = os.path.join(BASE_DIR, "configs", f".tmp_ingestion_{adapter_name}.yaml")
    with open(tmp_cfg, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg_patch, f, allow_unicode=True, sort_keys=False)

    started_at = _now()
    status = "running"
    message = ""
    error = ""
    result = {}
    used_attempts = 0
    job_id = "SJ" + datetime.now().strftime("%Y%m%d%H%M%S%f")

    # Insert a "running" log row first so UI can show state immediately.
    conn = connect(DB_PATH)
    upsert_table(
        conn,
        "sync_job_log",
        pd.DataFrame(
            [
                {
                    "job_id": job_id,
                    "adapter_name": adapter_name,
                    "status": "running",
                    "attempts": 0,
                    "retry_count": 0,
                    "started_at": started_at,
                    "finished_at": "",
                    "message": "running",
                    "error": "",
                    "stats_json": "",
                }
            ]
        ),
        key_cols=["job_id"],
    )
    conn.commit()
    conn.close()
    for attempt in range(1, retries + 1):
        used_attempts = attempt
        try:
            result = run_ingestion(
                config_path=tmp_cfg,
                output_report=os.path.join(BASE_DIR, "reports", f"etl_quality_{adapter_name}.json"),
                governance_report=os.path.join(BASE_DIR, "reports", f"data_governance_{adapter_name}.json"),
            )
            failed = [r for r in result.get("reports", []) if r.get("passed") is False]
            if failed:
                status = "partial"
                message = f"quality_failed={len(failed)}"
            else:
                status = "success"
                message = "ok"
            break
        except Exception as e:
            status = "failed"
            message = str(e)
            error = message
            if attempt >= retries:
                break

    sync_stats = _sync_all_data(run_ai=False)
    finished_at = _now()
    row = {
        "job_id": job_id,
        "adapter_name": adapter_name,
        "status": status,
        "attempts": used_attempts,
        "retry_count": max(int(used_attempts) - 1, 0),
        "started_at": started_at,
        "finished_at": finished_at,
        "message": message,
        "error": error,
        "stats_json": json.dumps({"ingestion": result, "sync": sync_stats}, ensure_ascii=False),
    }
    conn = connect(DB_PATH)
    upsert_table(conn, "sync_job_log", pd.DataFrame([row]), key_cols=["job_id"])
    conn.commit()
    conn.close()
    _record_action(
        actor_role="auditor",
        action="adapter_sync",
        target_type="adapter",
        target_id=adapter_name,
        note=f"{status} ({message})",
        after_snapshot=row,
    )
    return {"adapter": adapter_name, "status": status, "message": message, "job": row, "sync": sync_stats}


@app.post("/api/sync/adapters/run")
def api_sync_adapters_run(payload: dict):
    adapter = str(payload.get("adapter", "all")).strip() or "all"
    retries = payload.get("retries", 2)
    adapters = list(ADAPTER_GROUPS.keys()) if adapter == "all" else [adapter]
    results = []
    for item in adapters:
        results.append(_run_adapter_sync(item, retries=int(retries)))
    return {"ok": True, "results": results}


@app.get("/api/sync/logs")
def api_sync_logs(limit: int = 30):
    df = query_df(DB_PATH, "SELECT * FROM sync_job_log ORDER BY started_at DESC")
    if df.empty:
        return {"logs": []}
    return {"logs": df.head(limit).fillna("").to_dict(orient="records")}


@app.get("/api/data/governance")
def api_data_governance():
    df = query_df(DB_PATH, "SELECT * FROM data_governance ORDER BY created_at DESC")
    etl_state = query_df(DB_PATH, "SELECT * FROM etl_state ORDER BY last_sync DESC")
    sync_logs = query_df(DB_PATH, "SELECT * FROM sync_job_log ORDER BY started_at DESC LIMIT 20")
    rule_meta = query_df(DB_PATH, "SELECT * FROM rule_library_meta ORDER BY updated_at DESC LIMIT 1")
    if df.empty:
        return {
            "rows": [],
            "etl_state": etl_state.fillna("").to_dict(orient="records"),
            "sync_logs": sync_logs.fillna("").to_dict(orient="records"),
            "rule_meta": rule_meta.fillna("").to_dict(orient="records"),
        }
    rows = []
    for _, row in df.iterrows():
        issues = []
        profile = {}
        try:
            issues = json.loads(row.get("issues_json", "") or "{}").get("issues", [])
        except Exception:
            issues = []
        try:
            profile = json.loads(row.get("profile_json", "") or "{}")
        except Exception:
            profile = {}
        rows.append(
            {
                "table_name": row.get("table_name", ""),
                "table_label": TABLE_LABELS.get(row.get("table_name", ""), row.get("table_name", "")),
                "quality_score": row.get("quality_score", 0),
                "issues": issues,
                "profile": profile,
                "created_at": row.get("created_at", ""),
            }
        )
    return {
        "rows": rows,
        "etl_state": etl_state.fillna("").to_dict(orient="records"),
        "sync_logs": sync_logs.fillna("").to_dict(orient="records"),
        "rule_meta": rule_meta.fillna("").to_dict(orient="records"),
    }


@app.get("/api/rules/app_config")
def api_rules_app_config():
    return {"config": APP_CONFIG}


@app.get("/api/policy/reference")
def api_policy_reference():
    return {"reference": _load_policy_reference()}


@app.post("/api/policy/reference")
def api_policy_reference_update(payload: dict):
    ref = payload.get("reference")
    yaml_text = payload.get("yaml")
    updated_by = str(payload.get("updated_by", "auditor")).strip() or "auditor"
    if isinstance(ref, dict):
        target = dict(ref)
    elif isinstance(yaml_text, str):
        try:
            target = yaml.safe_load(yaml_text) or {}
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"invalid policy yaml: {e}")
    else:
        raise HTTPException(status_code=400, detail="reference or yaml is required")

    target["updated_by"] = updated_by
    target["updated_at"] = _now()
    saved = _save_policy_reference(target)
    _record_action(
        actor_role=updated_by if updated_by in ROLE_LEVEL_SCORE else "auditor",
        action="update_policy_reference",
        target_type="config",
        target_id="policy_reference",
        note=f"policy reference updated to {saved.get('version', '')}",
        after_snapshot={"version": saved.get("version", ""), "sections": [k for k in saved.keys() if isinstance(saved.get(k), list)]},
    )
    return {"ok": True, "reference": saved}


@app.post("/api/rules/app_config")
def api_rules_app_config_update(payload: dict):
    patch = payload.get("patch", {})
    cfg = load_config(CONFIG_PATH)
    cfg = _deep_merge(cfg, patch)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
    APP_CONFIG.clear()
    APP_CONFIG.update(cfg)
    global DB_PATH
    DB_PATH = _resolve_db_path(APP_CONFIG)
    init_db(DB_PATH)
    _record_action(
        actor_role="auditor",
        action="update_app_config",
        target_type="config",
        target_id="app_config",
        note="更新应用配置",
        after_snapshot={"patch_keys": list(patch.keys())},
    )
    return {"ok": True}


@app.get("/api/rules/governance")
def api_rules_governance():
    gov_path = os.path.join(BASE_DIR, "configs", "data_governance.yaml")
    if not os.path.exists(gov_path):
        return PlainTextResponse("", status_code=200)
    with open(gov_path, "r", encoding="utf-8") as f:
        return PlainTextResponse(f.read(), status_code=200)


@app.post("/api/rules/governance")
def api_rules_governance_update(payload: dict):
    content = payload.get("yaml", "")
    gov_path = os.path.join(BASE_DIR, "configs", "data_governance.yaml")
    with open(gov_path, "w", encoding="utf-8") as f:
        f.write(content)
    _record_action(
        actor_role="auditor",
        action="update_governance_yaml",
        target_type="config",
        target_id="data_governance",
        note="更新治理规则YAML",
    )
    return {"ok": True}


@app.get("/api/rules/library")
def api_rules_library():
    library = _load_rule_library()
    _upsert_rule_meta(library)
    return {"library": library}


@app.post("/api/rules/library")
def api_rules_library_update(payload: dict):
    library = payload.get("library")
    yaml_text = payload.get("yaml")
    updated_by = str(payload.get("updated_by", "auditor")).strip() or "auditor"
    version = str(payload.get("version", "")).strip()

    if isinstance(library, dict):
        target = dict(library)
    elif isinstance(yaml_text, str):
        try:
            target = yaml.safe_load(yaml_text) or {}
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"yaml parse error: {e}")
    else:
        raise HTTPException(status_code=400, detail="library or yaml is required")

    if version:
        target["version"] = version
    target["updated_by"] = updated_by
    target["updated_at"] = _now()
    saved = _save_rule_library(target)
    _record_action(
        actor_role=updated_by,
        action="update_rule_library",
        target_type="rule_library",
        target_id=saved.get("version", "v1.0.0"),
        note="规则库更新",
        after_snapshot={"rules": len(saved.get("rules", []))},
    )
    return {"ok": True, "library": saved}


@app.post("/api/rules/library/toggle")
def api_rules_library_toggle(payload: dict):
    rule_id = str(payload.get("rule_id", "")).strip()
    enabled = payload.get("enabled")
    if not rule_id or enabled is None:
        raise HTTPException(status_code=400, detail="rule_id and enabled are required")
    library = _load_rule_library()
    updated = False
    for rule in library.get("rules", []):
        if str(rule.get("rule_id", "")).strip() == rule_id:
            rule["enabled"] = bool(enabled)
            updated = True
            break
    if not updated:
        raise HTTPException(status_code=404, detail="rule not found")
    library["updated_at"] = _now()
    library["updated_by"] = str(payload.get("updated_by", "auditor"))
    saved = _save_rule_library(library)
    return {"ok": True, "library": saved}


@app.get("/api/rules/hits")
def api_rule_hits(limit: int = 100, project_id: Optional[str] = None):
    sql = "SELECT * FROM rule_hit_log"
    params = []
    if project_id:
        sql += " WHERE project_id = ?"
        params.append(project_id)
    sql += " ORDER BY created_at DESC"
    df = query_df(DB_PATH, sql, params)
    if df.empty:
        return {"hits": []}
    return {"hits": df.head(limit).fillna("").to_dict(orient="records")}


@app.get("/api/process/events")
def api_process_events(
    request: Request,
    role: Optional[str] = None,
    project_id: Optional[str] = None,
    limit: int = 200,
):
    role_val, user_id, dept_id = _resolve_role(role, request)
    limit = max(1, min(int(limit), 500))

    if role_val == "auditor":
        allowed_ids = []
    else:
        allowed_ids = _scoped_project_ids(role_val, user_id, dept_id, project_id=project_id)
        if not allowed_ids:
            return {
                "events": [],
                "summary": {"total": 0, "projects": 0, "types": {}},
                "filters": {"project_id": project_id or "", "role": role_val},
            }

    sql = "SELECT * FROM process_deadline_event"
    params: list[object] = []
    if project_id:
        sql += " WHERE project_id = ?"
        params.append(project_id)
    elif allowed_ids:
        placeholders = ",".join(["?"] * len(allowed_ids))
        sql += f" WHERE project_id IN ({placeholders})"
        params.extend(allowed_ids)
    sql += " ORDER BY event_time DESC, created_at DESC"

    df = query_df(DB_PATH, sql, params)
    if df.empty:
        return {
            "events": [],
            "summary": {"total": 0, "projects": 0, "types": {}},
            "filters": {"project_id": project_id or "", "role": role_val},
        }

    df = df.head(limit).copy()
    df["event_type_label"] = df["event_type"].astype(str).apply(lambda x: PROCESS_EVENT_LABELS.get(x, x))
    rows = df.fillna("").to_dict(orient="records")
    type_counts = df["event_type"].astype(str).value_counts().to_dict()
    return {
        "events": rows,
        "summary": {
            "total": int(len(rows)),
            "projects": int(df["project_id"].astype(str).nunique()),
            "types": {PROCESS_EVENT_LABELS.get(k, k): int(v) for k, v in type_counts.items()},
        },
        "filters": {"project_id": project_id or "", "role": role_val},
    }


@app.post("/api/process/events")
def api_process_event_create(payload: dict, request: Request, role: Optional[str] = None):
    role_val, user_id, dept_id = _resolve_role(role, request)
    project_id = str(payload.get("project_id", "")).strip()
    event_type = str(payload.get("event_type", "")).strip()
    event_time_raw = str(payload.get("event_time", "")).strip()
    note = str(payload.get("note", "")).strip()
    actor_id = str(payload.get("actor_id", "") or user_id or "").strip()
    actor_role = str(payload.get("actor_role", role_val)).strip().lower() or role_val
    if actor_role not in ROLE_LEVEL_SCORE:
        actor_role = role_val

    if not project_id:
        raise HTTPException(status_code=400, detail="project_id is required")
    if event_type not in PROCESS_EVENT_LABELS:
        raise HTTPException(status_code=400, detail=f"event_type must be one of {', '.join(PROCESS_EVENT_ORDER)}")
    proj_df = query_df(DB_PATH, "SELECT project_id FROM projects WHERE project_id = ? LIMIT 1", [project_id])
    if proj_df.empty:
        raise HTTPException(status_code=404, detail="project not found")

    allowed_ids = _scoped_project_ids(role_val, user_id, dept_id, project_id=project_id)
    if role_val != "auditor" and not allowed_ids:
        raise HTTPException(status_code=403, detail="No access to this project")

    parsed_dt = _parse_dt_flexible(event_time_raw) if event_time_raw else datetime.now()
    if parsed_dt is None:
        raise HTTPException(status_code=400, detail="event_time format invalid")
    event_time = parsed_dt.strftime("%Y-%m-%d %H:%M:%S")
    event_id = "PE" + datetime.now().strftime("%Y%m%d%H%M%S%f")

    conn = connect(DB_PATH)
    conn.execute(
        """
        INSERT INTO process_deadline_event (
            event_id, project_id, event_type, event_time, note, actor_id, actor_role, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (event_id, project_id, event_type, event_time, note[:500], actor_id, actor_role, _now()),
    )
    conn.commit()
    conn.close()
    _export_tables_to_csv(_output_data_dir_abs(), tables=["process_deadline_event"])

    scan_after_insert = bool(payload.get("scan_after_insert", True))
    create_tasks_req = bool(payload.get("create_tasks", True))
    task_auto_enabled = create_tasks_req and role_val in ("auditor", "dean")
    scan_result = None
    if scan_after_insert:
        scan_result = _scan_process_deadlines(project_id=project_id, create_tasks=task_auto_enabled, actor_role=role_val)

    _record_action(
        actor_role=role_val,
        action="process_event_create",
        target_type="project",
        target_id=project_id,
        note=f"event={event_type}",
        after_snapshot={
            "event_id": event_id,
            "event_type": event_type,
            "event_time": event_time,
            "scan_after_insert": scan_after_insert,
            "create_tasks": task_auto_enabled,
        },
    )
    return {
        "ok": True,
        "event": {
            "event_id": event_id,
            "project_id": project_id,
            "event_type": event_type,
            "event_type_label": PROCESS_EVENT_LABELS.get(event_type, event_type),
            "event_time": event_time,
            "note": note[:500],
            "actor_id": actor_id,
            "actor_role": actor_role,
        },
        "scan": scan_result,
        "task_auto_enabled": task_auto_enabled,
    }


@app.get("/api/process/deadlines")
def api_process_deadlines_view(
    request: Request,
    role: Optional[str] = None,
    project_id: Optional[str] = None,
):
    role_val, user_id, dept_id = _resolve_role(role, request)
    result = _scan_process_deadlines_scoped(
        role_val=role_val,
        user_id=user_id,
        dept_id=dept_id,
        project_id=project_id,
        create_tasks=False,
    )
    result["filters"] = {"project_id": project_id or "", "role": role_val}
    return result


@app.post("/api/process/deadlines/scan")
def api_process_deadlines_scan(payload: dict, request: Request, role: Optional[str] = None):
    role_val, user_id, dept_id = _resolve_role(role, request)
    project_id = str(payload.get("project_id", "")).strip() or None
    create_tasks = bool(payload.get("create_tasks", True))
    if create_tasks and role_val not in ("auditor", "dean"):
        raise HTTPException(status_code=403, detail="Only auditor/dean can create overdue tasks")

    result = _scan_process_deadlines_scoped(
        role_val=role_val,
        user_id=user_id,
        dept_id=dept_id,
        project_id=project_id,
        create_tasks=create_tasks,
    )
    _record_action(
        actor_role=role_val,
        action="process_deadline_scan",
        target_type="project",
        target_id=project_id or "ALL",
        note=f"create_tasks={create_tasks}",
        after_snapshot={"summary": result.get("summary", {}), "tasks": result.get("tasks", {})},
    )
    result["ok"] = True
    result["filters"] = {"project_id": project_id or "", "role": role_val}
    return result


@app.get("/api/audit/cases")
def api_audit_cases(limit: int = 5):
    df = query_df(DB_PATH, "SELECT * FROM audit_case ORDER BY created_at DESC")
    if df.empty:
        return {"cases": []}
    df = df.head(limit)
    df["status"] = df["status"].apply(lambda v: _map_value(v, AUDIT_STATUS_LABELS))
    df["stage"] = df["stage"].apply(lambda v: _map_value(v, STAGE_LABELS))
    df["priority"] = df["priority"].apply(lambda v: _map_value(v, PRIORITY_LABELS))
    rows = []
    for _, row in df.iterrows():
        rows.append(
            {
                "id": row.get("case_id", ""),
                "project_id": row.get("project_id", ""),
                "status": row.get("status", ""),
                "summary": row.get("summary", ""),
                "stage": row.get("stage", ""),
                "sla": row.get("sla_due", ""),
                "priority": row.get("priority", ""),
                "assignee_id": row.get("assignee_id", ""),
                "updated_at": row.get("updated_at", ""),
            }
        )
    return {"cases": rows}


@app.post("/api/audit/cases")
def api_audit_create(payload: dict):
    project_id = payload.get("project_id", "")
    expense_id = payload.get("expense_id", "")
    summary = payload.get("summary", "鎵ц鐜囧紓甯搁渶澶嶆牳")
    owner_role = payload.get("owner_role", "auditor")
    status = payload.get("status", "pending")
    stage = payload.get("stage", "approval")
    assignee_role = payload.get("assignee_role", "")
    assignee_id = payload.get("assignee_id", "")
    priority = payload.get("priority", "normal")

    if not project_id or not expense_id:
        raise HTTPException(status_code=400, detail="请选择项目和支出")

    case_id = "CASE" + datetime.now().strftime("%Y%m%d%H%M%S%f")
    sla_due = calc_sla_due(stage, APP_CONFIG, project_id=project_id)
    conn = connect(DB_PATH)
    create_case(
        conn,
        case_id,
        project_id,
        expense_id,
        summary,
        owner_role,
        status=status,
        stage=stage,
        assignee_role=assignee_role,
        assignee_id=assignee_id,
        sla_due=sla_due,
        priority=priority,
    )
    add_log(conn, "LOG" + datetime.now().strftime("%Y%m%d%H%M%S%f"), case_id, "create", summary, owner_role)
    conn.close()
    return {"case_id": case_id}


@app.post("/api/audit/actions")
def api_audit_action(payload: dict):
    case_id = payload.get("case_id", "")
    action = payload.get("action", "")
    actor_role = payload.get("actor_role", "auditor")
    assignee_role = payload.get("assignee_role", "")
    assignee_id = payload.get("assignee_id", "")
    note = payload.get("note", "流程更新")

    if not case_id or not action:
        raise HTTPException(status_code=400, detail="case_id/action 不能为空")

    def map_action(action_name: str) -> tuple[str, str]:
        if action_name in ("提交审批", "submit"):
            return "pending", "approval"
        if action_name in ("审核通过", "approve"):
            return "closed", "closed"
        if action_name in ("要求整改", "request_rectification"):
            return "in_review", "rectification"
        if action_name in ("整改完成", "rectification_done"):
            return "pending", "approval"
        if action_name in ("关闭", "close"):
            return "closed", "closed"
        return "pending", "approval"

    new_status, new_stage = map_action(action)
    case_project_df = query_df(DB_PATH, "SELECT project_id FROM audit_case WHERE case_id = ? LIMIT 1", [case_id])
    case_project_id = str(case_project_df.iloc[0].get("project_id", "")) if not case_project_df.empty else ""
    new_due = "" if new_stage == "closed" else calc_sla_due(new_stage, APP_CONFIG, project_id=case_project_id)
    conn = connect(DB_PATH)
    update_case_status(
        conn,
        case_id,
        new_status,
        stage=new_stage,
        assignee_role=assignee_role,
        assignee_id=assignee_id,
        sla_due=new_due,
        last_action=action,
    )
    add_log(conn, "LOG" + datetime.now().strftime("%Y%m%d%H%M%S%f"), case_id, action, note, actor_role)
    conn.close()
    return {"ok": True}


@app.get("/api/audit/logs")
def api_audit_logs(case_id: str, limit: int = 20):
    if not case_id:
        return {"logs": []}
    df = query_df(DB_PATH, "SELECT * FROM audit_log WHERE case_id = ? ORDER BY created_at DESC", [case_id])
    if df.empty:
        return {"logs": []}
    df = df.head(limit)
    return {"logs": df.fillna("").to_dict(orient="records")}


@app.get("/api/audit/metrics")
def api_audit_metrics():
    cases_df = query_df(DB_PATH, "SELECT * FROM audit_case ORDER BY created_at DESC")
    if cases_df.empty:
        return {"metrics": {}, "sla_rows": []}

    cases_df = cases_df.copy()
    cases_df["sla_status"] = cases_df.apply(
        lambda r: sla_status(str(r.get("sla_due", "")), str(r.get("status", ""))), axis=1
    )

    def _parse_dt(value: object):
        try:
            return pd.to_datetime(value)
        except Exception:
            return pd.NaT

    now_ts = pd.Timestamp.now()
    created_ts = cases_df["created_at"].apply(_parse_dt) if "created_at" in cases_df.columns else pd.Series()
    updated_ts = cases_df["updated_at"].apply(_parse_dt) if "updated_at" in cases_df.columns else pd.Series()
    closed_mask = cases_df["status"] == "closed"
    close_days = (updated_ts - created_ts).dt.total_seconds() / 86400.0 if not updated_ts.empty else pd.Series()
    close_days = close_days[closed_mask] if not close_days.empty else pd.Series()
    avg_close_days = float(close_days.mean()) if not close_days.empty else 0.0

    overdue_count = int((cases_df.get("sla_status") == "overdue").sum()) if "sla_status" in cases_df.columns else 0
    total_cases = int(len(cases_df))
    pending_count = int((cases_df["status"] == "pending").sum())
    review_count = int((cases_df["stage"] == "approval").sum())
    rectify_count = int((cases_df["stage"] == "rectification").sum())
    closed_count = int((cases_df["status"] == "closed").sum())

    case_ids_all = cases_df["case_id"].dropna().tolist()
    logs_all = pd.DataFrame()
    if case_ids_all:
        placeholders = ",".join(["?"] * len(case_ids_all))
        logs_all = query_df(
            DB_PATH,
            f"SELECT * FROM audit_log WHERE case_id IN ({placeholders}) ORDER BY created_at ASC",
            case_ids_all,
        )

    def _first_time(case_id: str, actions: list[str]) -> pd.Timestamp | None:
        if logs_all.empty:
            return None
        view = logs_all[logs_all["case_id"] == case_id]
        if view.empty:
            return None
        view = view[view["action"].isin(actions)]
        if view.empty:
            return None
        return _parse_dt(view.iloc[0].get("created_at"))

    rectify_durations = []
    review_durations = []
    rectified_count = 0
    rectify_start_count = 0
    for cid in case_ids_all:
        rect_start = _first_time(cid, ["要求整改"])
        rect_end = _first_time(cid, ["整改完成", "审核通过", "关闭"])
        if rect_start:
            rectify_start_count += 1
        if rect_start and rect_end:
            rectify_durations.append((rect_end - rect_start).total_seconds() / 86400.0)
            rectified_count += 1
        review_start = _first_time(cid, ["提交审批"])
        review_end = _first_time(cid, ["审核通过", "要求整改"])
        if review_start and review_end:
            review_durations.append((review_end - review_start).total_seconds() / 86400.0)

    avg_rectify_days = float(pd.Series(rectify_durations).mean()) if rectify_durations else 0.0
    avg_review_days = float(pd.Series(review_durations).mean()) if review_durations else 0.0
    rect_close_rate = rectified_count / max(rectify_start_count, 1) if rectify_start_count else 0.0

    sla_df = cases_df.copy()
    sla_df["sla_due_dt"] = sla_df["sla_due"].apply(_parse_dt)
    sla_df["remaining_days"] = (sla_df["sla_due_dt"] - now_ts).dt.total_seconds() / 86400.0
    sla_df = sla_df.drop(columns=["sla_due_dt"])

    metrics = {
        "total": total_cases,
        "pending": pending_count,
        "review": review_count,
        "rectify": rectify_count,
        "closed": closed_count,
        "overdue": overdue_count,
        "avg_close_days": round(avg_close_days, 2),
        "avg_rectify_days": round(avg_rectify_days, 2),
        "avg_review_days": round(avg_review_days, 2),
        "rect_close_rate": round(rect_close_rate, 4),
    }
    return {"metrics": metrics, "sla_rows": sla_df.fillna("").to_dict(orient="records")}


def _risk_rank(val: object) -> int:
    text = str(val or "").strip().lower()
    if text in ("high", "高"):
        return 3
    if text in ("medium", "中"):
        return 2
    if text in ("low", "低"):
        return 1
    return 0


def _slice_by_project_ids(df: pd.DataFrame, project_ids: set[str], project_col: str = "project_id") -> pd.DataFrame:
    if df.empty:
        return df
    if project_col not in df.columns:
        return df.iloc[0:0].copy()
    if not project_ids:
        return df.iloc[0:0].copy()
    return df[df[project_col].astype(str).isin(project_ids)].copy()


def _build_role_dashboard_payload(role_val: str, user_id: str, dept_id: str) -> dict:
    projects = query_df(
        DB_PATH,
        "SELECT project_id, project_name, leader_id, dept_id, risk_level, risk_score, status FROM projects ORDER BY rowid DESC",
    )
    scoped_projects = _filter_projects_for_role(projects, role_val, user_id, dept_id)

    missing_scope = False
    if role_val == "owner" and not user_id:
        missing_scope = True
        scoped_projects = scoped_projects.iloc[0:0].copy()
    if role_val == "dean" and not dept_id:
        missing_scope = True
        scoped_projects = scoped_projects.iloc[0:0].copy()

    project_ids = set(scoped_projects["project_id"].astype(str).tolist()) if not scoped_projects.empty else set()

    risk_series = scoped_projects["risk_level"].astype(str).str.lower() if not scoped_projects.empty else pd.Series(dtype=str)
    high_risk = int(risk_series.isin(["high", "高"]).sum()) if not scoped_projects.empty else 0
    medium_risk = int(risk_series.isin(["medium", "中"]).sum()) if not scoped_projects.empty else 0
    low_risk = int(risk_series.isin(["low", "低"]).sum()) if not scoped_projects.empty else 0
    auto_risk = max(int(len(scoped_projects)) - high_risk - medium_risk - low_risk, 0)

    status_series = scoped_projects["status"].astype(str).str.lower() if not scoped_projects.empty else pd.Series(dtype=str)
    ongoing_cnt = int(status_series.isin(["ongoing", "在研"]).sum()) if not scoped_projects.empty else 0
    completed_cnt = int(status_series.isin(["completed", "已结题"]).sum()) if not scoped_projects.empty else 0
    paused_cnt = int(status_series.isin(["paused", "暂停"]).sum()) if not scoped_projects.empty else 0

    exec_df = query_df(DB_PATH, "SELECT project_id, cost_category, execution_rate FROM execution_rate WHERE cost_category = 'overall'")
    exec_df = _slice_by_project_ids(exec_df, project_ids, "project_id")
    avg_exec = float(exec_df["execution_rate"].mean()) if not exec_df.empty else 0.0

    case_df = query_df(
        DB_PATH,
        "SELECT case_id, project_id, status, stage, priority, summary, sla_due FROM audit_case ORDER BY created_at DESC",
    )
    case_df = _slice_by_project_ids(case_df, project_ids, "project_id")
    total_cases = int(len(case_df))
    closed_cases = int((case_df["status"].astype(str) == "closed").sum()) if not case_df.empty else 0
    open_cases = max(total_cases - closed_cases, 0)
    close_rate = closed_cases / max(total_cases, 1) if total_cases else 0.0

    overdue_cases = 0
    if not case_df.empty and "sla_due" in case_df.columns:
        due = pd.to_datetime(case_df["sla_due"], errors="coerce")
        now_ts = pd.Timestamp.now()
        case_open = case_df["status"].astype(str) != "closed"
        overdue_cases = int(((due < now_ts) & case_open).sum())

    expense_df = query_df(DB_PATH, "SELECT project_id, expense_id FROM expense_detail")
    expense_df = _slice_by_project_ids(expense_df, project_ids, "project_id")
    expense_ids = set(expense_df["expense_id"].astype(str).tolist()) if not expense_df.empty else set()
    expense_total = len(expense_ids)

    voucher_df = query_df(DB_PATH, "SELECT expense_id FROM voucher")
    voucher_ids = set(voucher_df["expense_id"].astype(str).tolist()) if not voucher_df.empty else set()
    mm_df = query_df(DB_PATH, "SELECT expense_id FROM multimodal_evidence")
    mm_ids = set(mm_df["expense_id"].astype(str).tolist()) if not mm_df.empty else set()

    voucher_covered = len(expense_ids & voucher_ids)
    mm_covered = len(expense_ids & mm_ids)
    voucher_ratio = voucher_covered / expense_total if expense_total else 0.0
    mm_ratio = mm_covered / expense_total if expense_total else 0.0

    process_scan = _scan_process_deadlines_scoped(
        role_val=role_val,
        user_id=user_id,
        dept_id=dept_id,
        project_id=None,
        create_tasks=False,
    )
    process_summary = process_scan.get("summary", {}) if isinstance(process_scan, dict) else {}
    process_overdue = int(process_summary.get("overdue", 0) or 0)
    process_warn = int(process_summary.get("warn", 0) or 0)

    if role_val == "owner":
        cards = [
            {"label": "我的项目", "value": str(len(scoped_projects))},
            {"label": "进行中事项", "value": str(open_cases)},
            {"label": "凭证覆盖率", "value": f"{voucher_ratio:.0%}"},
            {"label": "多模态覆盖率", "value": f"{mm_ratio:.0%}"},
        ]
    elif role_val == "dean":
        cards = [
            {"label": "院系项目", "value": str(len(scoped_projects))},
            {"label": "在研项目", "value": str(ongoing_cnt)},
            {"label": "流程预警", "value": str(process_warn + process_overdue)},
            {"label": "审计闭环率", "value": f"{close_rate:.0%}"},
        ]
    else:
        cards = [
            {"label": "监管项目", "value": str(len(scoped_projects))},
            {"label": "高风险项目", "value": str(high_risk)},
            {"label": "流程超期", "value": str(process_overdue)},
            {"label": "平均执行率", "value": f"{avg_exec:.1%}"},
        ]

    case_queue = []
    if not case_df.empty:
        view = case_df[case_df["status"].astype(str) != "closed"].head(6)
        case_queue = [
            f"{str(r.get('case_id', '--'))} · {AUDIT_STATUS_LABELS.get(str(r.get('status', '')), str(r.get('status', '--')))} · {str(r.get('summary', '--'))[:30]}"
            for r in view.to_dict(orient="records")
        ]

    process_alerts = []
    process_priority_distribution = {"high": 0, "normal": 0, "low": 0}
    for row in (process_scan.get("items", []) if isinstance(process_scan, dict) else []):
        p = str(row.get("priority", "")).strip().lower()
        if p in process_priority_distribution:
            process_priority_distribution[p] += 1
        st = str(row.get("status", "")).strip().lower()
        if st not in ("overdue", "warn"):
            continue
        label = "\u8d85\u671f" if st == "overdue" else "\u9884\u8b66"
        rule_name = str(row.get("rule_name", row.get("rule_id", "--")))
        detail = str(row.get("detail", "")).strip()
        if len(detail) > 26:
            detail = detail[:26] + "..."
        process_alerts.append(
            f"{str(row.get('project_id', '--'))} | {rule_name} | {label} | {detail}"
        )
        if len(process_alerts) >= 6:
            break

    action_items: list[str] = []
    if missing_scope:
        action_items.append("请先填写角色范围：项目负责人需用户ID，院系负责人需院系ID。")
    if role_val == "owner":
        if voucher_ratio < 0.85:
            action_items.append(f"凭证覆盖率仅 {voucher_ratio:.0%}，优先补全未关联合规凭证。")
        if mm_ratio < 0.7:
            action_items.append(f"多模态覆盖率仅 {mm_ratio:.0%}，补充图片/音频证据增强可追溯性。")
        if process_overdue > 0:
            action_items.append(f"存在 {process_overdue} 条流程超期，建议按整改优先级逐条清理。")
    elif role_val == "dean":
        if high_risk > 0:
            action_items.append(f"当前院系高风险项目 {high_risk} 个，建议先处理预算偏离最高的项目。")
        if open_cases > 0:
            action_items.append(f"待闭环审计事项 {open_cases} 条，建议按 SLA 过期风险排序处理。")
        if process_warn + process_overdue > 0:
            action_items.append(f"流程预警 {process_warn + process_overdue} 条，建议统一压缩审批链路。")
    else:
        if process_overdue > 0:
            action_items.append(f"流程超期 {process_overdue} 条，建议立即下发整改任务并跟踪关闭。")
        if high_risk > 0:
            action_items.append(f"高风险项目 {high_risk} 个，建议抽检其凭证链与规则命中记录。")
        if overdue_cases > 0:
            action_items.append(f"审计案例超期 {overdue_cases} 条，建议按优先级进行督办。")
    if not action_items:
        action_items.append("当前角色范围内暂无显著风险，建议保持每周例行复核。")

    top_projects = []
    if not scoped_projects.empty:
        top_df = scoped_projects.copy()
        top_df["_risk_rank"] = top_df["risk_level"].apply(_risk_rank)
        top_df["_risk_score"] = pd.to_numeric(top_df["risk_score"], errors="coerce").fillna(0)
        top_df = top_df.sort_values(by=["_risk_rank", "_risk_score", "project_id"], ascending=[False, False, False]).head(6)
        for _, row in top_df.iterrows():
            top_projects.append(
                {
                    "project_id": str(row.get("project_id", "")),
                    "project_name": str(row.get("project_name", "")),
                    "risk_level": _map_value(row.get("risk_level", ""), RISK_LEVEL_LABELS),
                    "status": _map_value(row.get("status", ""), PROJECT_STATUS_LABELS),
                }
            )

    return {
        "role": role_val,
        "role_label": ROLE_TEXT.get(role_val, role_val),
        "scope": {"user_id": user_id, "dept_id": dept_id},
        "missing_scope": missing_scope,
        "cards": cards,
        "risk_distribution": {
            "high": high_risk,
            "medium": medium_risk,
            "low": low_risk,
            "pending": auto_risk,
        },
        "status_distribution": {
            "ongoing": ongoing_cnt,
            "completed": completed_cnt,
            "paused": paused_cnt,
        },
        "process_priority_distribution": process_priority_distribution,
        "queue": case_queue,
        "process_alerts": process_alerts,
        "action_items": action_items,
        "top_projects": top_projects,
        "updated_at": _now(),
    }


@app.get("/api/dashboard/role")
def api_dashboard_role(request: Request, role: Optional[str] = None):
    role_val, user_id, dept_id = _resolve_role(role, request)
    return _build_role_dashboard_payload(role_val=role_val, user_id=user_id, dept_id=dept_id)


@app.get("/api/kpi")
def api_kpi():
    projects = query_df(DB_PATH, "SELECT project_id, risk_level, status FROM projects")
    exec_rate = query_df(DB_PATH, "SELECT execution_rate, cost_category FROM execution_rate")
    audit_case = query_df(DB_PATH, "SELECT status FROM audit_case")
    total_projects = len(projects)
    high_risk = int((projects["risk_level"].astype(str).str.lower().isin(["high", "高"]).sum())) if not projects.empty else 0
    overall = exec_rate[exec_rate["cost_category"] == "overall"] if not exec_rate.empty else pd.DataFrame()
    avg_exec = float(overall["execution_rate"].mean()) if not overall.empty else 0.0
    closed = int((audit_case["status"] == "closed").sum()) if not audit_case.empty else 0
    total_cases = len(audit_case)
    close_rate = closed / max(total_cases, 1) if total_cases else 0.0
    return {
        "kpis": [
            {"label": "在研项目", "value": str(total_projects)},
            {"label": "高风险项目", "value": str(high_risk)},
            {"label": "平均执行率", "value": f"{avg_exec:.1%}"},
            {"label": "审计闭环率", "value": f"{close_rate:.0%}"},
        ]
    }
@app.get("/api/governance/summary")
def api_governance_summary():
    latest = _latest_governance_snapshot(DB_PATH)
    if latest.empty:
        return {"tables": []}
    rows = []
    for _, row in latest.iterrows():
        rows.append(
            {
                "name": TABLE_LABELS.get(row["table_name"], row["table_name"]),
                "score": float(row.get("quality_score", 0) or 0),
            }
        )
    return {"tables": rows}


@app.get("/api/demo/closure")
def api_demo_closure():
    projects = query_df(DB_PATH, "SELECT project_id, risk_level FROM projects")
    analysis = query_df(DB_PATH, "SELECT project_id, anomaly_score, performance_score FROM ai_analysis")
    cases = query_df(DB_PATH, "SELECT case_id, status, stage FROM audit_case")

    total_projects = int(len(projects))
    high_risk = int((projects["risk_level"].astype(str).str.lower().isin(["high", "高"]).sum())) if not projects.empty else 0
    risk_rate = round(high_risk / max(total_projects, 1), 4) if total_projects else 0.0

    avg_anomaly = float(analysis["anomaly_score"].mean()) if not analysis.empty else 0.0
    avg_performance = float(analysis["performance_score"].mean()) if not analysis.empty else 0.0

    total_cases = int(len(cases))
    closed_cases = int((cases["status"] == "closed").sum()) if not cases.empty else 0
    rectify_cases = int((cases["stage"] == "rectification").sum()) if not cases.empty else 0
    close_rate = round(closed_cases / max(total_cases, 1), 4) if total_cases else 0.0

    return {
        "risk": {
            "total_projects": total_projects,
            "high_risk_projects": high_risk,
            "high_risk_ratio": risk_rate,
        },
        "performance": {
            "avg_anomaly_score": round(avg_anomaly, 2),
            "avg_performance_score": round(avg_performance, 2),
        },
        "rectification": {
            "total_cases": total_cases,
            "rectification_cases": rectify_cases,
            "closed_cases": closed_cases,
            "close_rate": close_rate,
        },
        "narrative": [
            f"风险：共 {total_projects} 个项目，高风险 {high_risk} 个。",
            f"绩效：平均异常分 {avg_anomaly:.1f}，平均绩效分 {avg_performance:.1f}。",
            f"整改：案例总数 {total_cases}，闭环率 {close_rate:.0%}。",
        ],
    }


@app.get("/api/twin/scenario")
def api_twin_scenario(project_id: Optional[str] = None):
    rows, baseline = _twin_baseline(project_id=project_id)
    result = _simulate_twin_strategies(rows, baseline, _default_twin_strategies())
    return result


@app.post("/api/twin/scenario/run")
def api_twin_scenario_run(payload: dict):
    project_id = payload.get("project_id")
    strategies = payload.get("strategies")
    rows, baseline = _twin_baseline(project_id=project_id)
    use_strategies = _default_twin_strategies()
    if isinstance(strategies, list):
        parsed = []
        for idx, s in enumerate(strategies):
            if not isinstance(s, dict):
                continue
            parsed.append(
                {
                    "id": str(s.get("id") or f"custom_{idx+1}"),
                    "name": str(s.get("name") or f"自定义策略{idx+1}"),
                    "budget_factor": float(s.get("budget_factor", 1.0)),
                    "efficiency_gain": float(s.get("efficiency_gain", 0.0)),
                    "risk_reduction": float(s.get("risk_reduction", 0.0)),
                    "close_rate_gain": float(s.get("close_rate_gain", 0.0)),
                    "note": str(s.get("note") or ""),
                }
            )
        if len(parsed) >= 3:
            use_strategies = parsed
    return _simulate_twin_strategies(rows, baseline, use_strategies)


@app.get("/api/chain/verify")
def api_chain_verify(project_id: Optional[str] = None):
    return _build_chain_verify_report(project_id=project_id)


@app.get("/api/chain/expense/{expense_id}")
def api_chain_expense(expense_id: str):
    chain_map = _build_chain_status_map([expense_id])
    meta = chain_map.get(str(expense_id), {})
    if not meta:
        return {"expense_id": expense_id, "exists": False, "chain": {}}
    row = {
        "expense_id": expense_id,
        "event_count": int(meta.get("event_count", 0)),
        "integrity_ok": bool(meta.get("integrity_ok", False)),
        "issues": meta.get("issues", []),
        "latest_chain_tx_id": str(meta.get("latest_chain_tx_id", "")),
        "latest_chain_time": str(meta.get("latest_chain_time", "")),
        "latest_block_hash": str(meta.get("latest_block_hash", "")),
        "status": "ok" if bool(meta.get("integrity_ok", False)) else "warn",
    }
    details = query_df(
        DB_PATH,
        """
        SELECT event_id, expense_id, project_id, source, payload_hash, voucher_hash, multimodal_hash,
               prev_block_hash, block_hash, block_height, chain_time, chain_tx_id, actor_role
        FROM audit_chain_event
        WHERE expense_id = ?
        ORDER BY block_height ASC, created_at ASC
        """,
        [expense_id],
    )
    return {
        "expense_id": expense_id,
        "exists": True,
        "chain": row,
        "events": details.fillna("").to_dict(orient="records"),
    }


@app.get("/api/evidence/verify")
def api_evidence_verify(project_id: Optional[str] = None):
    return _build_evidence_verify_report(project_id=project_id)


@app.get("/api/evidence/report/export")
def api_evidence_report_export(format: str = "json", project_id: Optional[str] = None):
    report = _build_evidence_verify_report(project_id=project_id)
    fmt = str(format or "json").lower()
    if fmt == "csv":
        rows = report.get("rows", [])
        df = pd.DataFrame(rows)
        if not df.empty and "issues" in df.columns:
            df["issues"] = df["issues"].apply(lambda x: " | ".join(x) if isinstance(x, list) else str(x or ""))
        buffer = io.BytesIO()
        df.to_csv(buffer, index=False, encoding="utf-8-sig")
        buffer.seek(0)
        suffix = project_id or "all"
        headers = {"Content-Disposition": f"attachment; filename=evidence_verify_{suffix}.csv"}
        return StreamingResponse(buffer, media_type="text/csv", headers=headers)

    body = json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8")
    buffer = io.BytesIO(body)
    suffix = project_id or "all"
    headers = {"Content-Disposition": f"attachment; filename=evidence_verify_{suffix}.json"}
    return StreamingResponse(buffer, media_type="application/json", headers=headers)


@app.get("/api/multimodal/eval")
def api_multimodal_eval(project_id: Optional[str] = None, threshold: float = 0.75, limit: int = 300):
    report = _build_multimodal_eval_report(project_id=project_id, threshold=threshold)
    limit = max(1, min(int(limit), 1000))
    report["rows"] = (report.get("rows") or [])[:limit]
    return report


@app.get("/api/multimodal/eval/export")
def api_multimodal_eval_export(
    format: str = "csv",
    project_id: Optional[str] = None,
    threshold: float = 0.75,
    only_errors: bool = True,
):
    report = _build_multimodal_eval_report(project_id=project_id, threshold=threshold)
    rows = report.get("rows", [])
    if only_errors:
        rows = [r for r in rows if r.get("status") in ("error", "warn")]

    fmt = str(format or "csv").lower()
    suffix = project_id or "all"
    if fmt == "json":
        body = json.dumps({**report, "rows": rows}, ensure_ascii=False, indent=2).encode("utf-8")
        buffer = io.BytesIO(body)
        headers = {"Content-Disposition": f"attachment; filename=multimodal_eval_{suffix}.json"}
        return StreamingResponse(buffer, media_type="application/json", headers=headers)

    df = pd.DataFrame(rows)
    if not df.empty and "issues" in df.columns:
        df["issues"] = df["issues"].apply(lambda x: " | ".join(x) if isinstance(x, list) else str(x or ""))
    buffer = io.BytesIO()
    df.to_csv(buffer, index=False, encoding="utf-8-sig")
    buffer.seek(0)
    headers = {"Content-Disposition": f"attachment; filename=multimodal_eval_{suffix}.csv"}
    return StreamingResponse(buffer, media_type="text/csv", headers=headers)


@app.get("/api/optimization")
def api_optimization(limit: int = 3):
    df = query_df(DB_PATH, "SELECT * FROM resource_optimization ORDER BY created_at DESC")
    if df.empty:
        return {"items": []}
    df = df.head(limit)
    items = []
    for _, row in df.iterrows():
        action = row.get("action", "")
        action_map = {"increase": "增加", "decrease": "减少", "keep": "保持"}
        action_cn = action_map.get(action, action)
        items.append(f"建议：{row.get('project_id', '')} {action_cn}预算 {row.get('delta_budget', 0)}")
    return {"items": items}
@app.get("/api/multimodal/summary")
def api_multimodal_summary():
    mm = query_df(DB_PATH, "SELECT evidence_type FROM multimodal_evidence")
    voucher = query_df(DB_PATH, "SELECT voucher_id FROM voucher")
    structured = query_df(DB_PATH, "SELECT evidence_type, keywords_json FROM evidence_structured")
    counts = mm["evidence_type"].value_counts().to_dict() if not mm.empty else {}
    total = int(sum(counts.values()))
    image_count = int(counts.get("image", 0))
    audio_count = int(counts.get("audio", 0))
    text_count = int(counts.get("text", 0))
    structured_count = int(len(structured))

    keyword_top = []
    if not structured.empty and "keywords_json" in structured.columns:
        words = []
        for raw in structured["keywords_json"].fillna("").tolist():
            try:
                arr = json.loads(raw) if isinstance(raw, str) else []
            except Exception:
                arr = []
            words.extend([str(x).strip() for x in arr if str(x).strip()])
        if words:
            word_df = pd.DataFrame({"w": words})
            keyword_top = word_df["w"].value_counts().head(5).index.tolist()

    return {
        "summary": [
            f"多模态证据 {total} 条（图片 {image_count} / 音频 {audio_count} / 文本 {text_count}）",
            f"结构化证据 {structured_count} 条，凭证数量 {len(voucher)} 条",
            f"高频关键词：{', '.join(keyword_top) if keyword_top else '暂无'}",
        ],
        "counts": {
            "total": total,
            "image": image_count,
            "audio": audio_count,
            "text": text_count,
            "structured": structured_count,
        },
        "keywords_top": keyword_top,
    }
@app.get("/api/ai/status")
def api_ai_status():
    cfg = APP_CONFIG

    def _status(key: str) -> str:
        item = cfg.get(key, {})
        return "已启用" if item.get("enabled", False) and not item.get("dry_run", True) else "未启用"

    library = _load_rule_library()
    _upsert_rule_meta(library)
    return {
        "rule_engine": {
            "provider": cfg.get("rule_engine", {}).get("ai_provider", ""),
            "model": cfg.get("rule_engine", {}).get("model", ""),
            "status": _status("rule_engine"),
        },
        "risk_ai": {
            "provider": cfg.get("risk_ai", {}).get("ai_provider", ""),
            "model": cfg.get("risk_ai", {}).get("model", ""),
            "status": _status("risk_ai"),
        },
        "multimodal_ai": {
            "provider": cfg.get("multimodal_ai", {}).get("ai_provider", ""),
            "model": cfg.get("multimodal_ai", {}).get("model", ""),
            "status": _status("multimodal_ai"),
        },
        "vision_ai": {
            "provider": cfg.get("vision_ai", {}).get("ai_provider", ""),
            "model": cfg.get("vision_ai", {}).get("model", ""),
            "status": _status("vision_ai"),
        },
        "active_profiles": {
            "rule": cfg.get("ai_switch", {}).get("rule", ""),
            "multimodal": cfg.get("ai_switch", {}).get("multimodal", ""),
        },
        "rule_library_version": library.get("version", "v1.0.0"),
    }


def _ai_patch_rule(profile: str) -> dict:
    p = str(profile or "").strip().lower()
    if p in ("nvidia", "nim", "meta", "llama", "nvidia_meta"):
        return {
            "ai_switch": {"rule": "nvidia"},
            "rule_engine": {
                "enabled": True,
                "ai_provider": "nvidia",
                "api_key_env": "NVIDIA_API_KEY",
                "endpoint": "https://integrate.api.nvidia.com/v1/chat/completions",
                "model": "meta/llama-4-maverick-17b-128e-instruct",
                "dry_run": False,
            },
            "risk_ai": {
                "enabled": True,
                "ai_provider": "nvidia",
                "api_key_env": "NVIDIA_API_KEY",
                "endpoint": "https://integrate.api.nvidia.com/v1/chat/completions",
                "model": "meta/llama-4-maverick-17b-128e-instruct",
                "dry_run": False,
            },
        }
    if p in ("off", "disabled"):
        return {
            "ai_switch": {"rule": "off"},
            "rule_engine": {"enabled": True, "dry_run": True},
            "risk_ai": {"enabled": True, "dry_run": True},
        }
    return {
        "ai_switch": {"rule": "zhipu"},
        "rule_engine": {
            "enabled": True,
            "ai_provider": "zhipu",
            "api_key_env": "ZHIPU_API_KEY",
            "endpoint": "",
            "model": "glm-4.7-flash",
            "dry_run": False,
        },
        "risk_ai": {
            "enabled": True,
            "ai_provider": "zhipu",
            "api_key_env": "ZHIPU_API_KEY",
            "endpoint": "",
            "model": "glm-4.7-flash",
            "dry_run": False,
        },
    }


def _ai_patch_multimodal(profile: str) -> dict:
    p = str(profile or "").strip().lower()
    if p in ("off", "disabled"):
        return {
            "ai_switch": {"multimodal": "off"},
            "multimodal_ai": {"enabled": True, "dry_run": True},
            "vision_ai": {"enabled": True, "dry_run": True},
        }
    return {
        "ai_switch": {"multimodal": "nvidia"},
        "multimodal_ai": {
            "enabled": True,
            "ai_provider": "nvidia",
            "api_key_env": "NVIDIA_API_KEY",
            "endpoint": "https://integrate.api.nvidia.com/v1/chat/completions",
            "model": "meta/llama-4-maverick-17b-128e-instruct",
            "dry_run": False,
        },
        "vision_ai": {
            "enabled": True,
            "ai_provider": "nvidia",
            "api_key_env": "NVIDIA_API_KEY",
            "endpoint": "https://integrate.api.nvidia.com/v1/chat/completions",
            "model": "meta/llama-4-maverick-17b-128e-instruct",
            "dry_run": False,
        },
    }


def _ai_profile_patch(profile: str) -> dict:
    """Backward-compatible: switch all channels at once."""
    p = str(profile or "").strip().lower()
    if p in ("hybrid", "mix", "zhipu+nvidia", "zhipu_nvidia"):
        return _deep_merge(_ai_patch_rule("zhipu"), _ai_patch_multimodal("nvidia"))
    if p in ("nvidia", "nim", "meta", "llama", "nvidia_meta"):
        return _deep_merge(_ai_patch_rule("nvidia"), _ai_patch_multimodal("nvidia"))
    if p in ("off", "disabled"):
        return _deep_merge(_ai_patch_rule("off"), _ai_patch_multimodal("off"))
    # Default: zhipu for rule, multimodal off.
    return _deep_merge(_ai_patch_rule("zhipu"), _ai_patch_multimodal("off"))


@app.get("/api/ai/providers")
def api_ai_providers():
    cfg = APP_CONFIG
    return {
        "active": {
            "rule": cfg.get("ai_switch", {}).get("rule", ""),
            "multimodal": cfg.get("ai_switch", {}).get("multimodal", ""),
        },
        "available": {
            "rule": [
                {"id": "zhipu", "label": "智谱 GLM（规则/风险）"},
                {"id": "nvidia", "label": "NVIDIA NIM / Llama4（规则/风险）"},
                {"id": "off", "label": "关闭（dry_run）"},
            ],
            "multimodal": [
                {"id": "nvidia", "label": "NVIDIA NIM / Llama4（多模态/视觉）"},
                {"id": "off", "label": "关闭（仅元数据）"},
            ],
            "preset": [
                {"id": "hybrid", "label": "混合模式：规则=智谱，多模态=NVIDIA"},
                {"id": "zhipu", "label": "纯智谱：规则=智谱，多模态=关闭"},
                {"id": "nvidia", "label": "纯NVIDIA：规则=NVIDIA，多模态=NVIDIA"},
            ],
        },
        "current": {
            "rule_engine": cfg.get("rule_engine", {}),
            "risk_ai": cfg.get("risk_ai", {}),
            "multimodal_ai": cfg.get("multimodal_ai", {}),
            "vision_ai": cfg.get("vision_ai", {}),
        },
    }


@app.post("/api/ai/providers/switch")
def api_ai_providers_switch(payload: dict):
    profile = str(payload.get("profile", "") or "").strip().lower()
    rule_profile = str(payload.get("rule_profile", "") or "").strip().lower()
    mm_profile = str(payload.get("multimodal_profile", "") or "").strip().lower()

    if rule_profile or mm_profile:
        patch: dict = {}
        if rule_profile:
            patch = _deep_merge(patch, _ai_patch_rule(rule_profile))
        if mm_profile:
            patch = _deep_merge(patch, _ai_patch_multimodal(mm_profile))
    else:
        patch = _ai_profile_patch(profile)
    cfg = load_config(CONFIG_PATH)
    cfg = _deep_merge(cfg, patch)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
    APP_CONFIG.clear()
    APP_CONFIG.update(cfg)
    _record_action(
        actor_role="auditor",
        action="switch_ai_provider",
        target_type="config",
        target_id="ai_switch",
        note=f"switch ai: profile={profile} rule={rule_profile} multimodal={mm_profile}",
        after_snapshot={"profile": profile, "rule_profile": rule_profile, "multimodal_profile": mm_profile},
    )
    return {
        "ok": True,
        "active": {
            "rule": APP_CONFIG.get("ai_switch", {}).get("rule", ""),
            "multimodal": APP_CONFIG.get("ai_switch", {}).get("multimodal", ""),
        },
    }
@app.get("/api/knowledge/stats")
def api_knowledge_stats():
    kb = load_knowledge_base(APP_CONFIG, base_dir=BASE_DIR)
    entries = kb.get("entries", []) if isinstance(kb, dict) else []

    by_category = {}
    by_profile = {}
    for item in entries:
        category = str(item.get("category", "general") or "general")
        by_category[category] = by_category.get(category, 0) + 1
        for profile in item.get("applies_to", []) or []:
            key = str(profile or "")
            if not key:
                continue
            by_profile[key] = by_profile.get(key, 0) + 1

    return {
        "enabled": bool(APP_CONFIG.get("knowledge_base", {}).get("enabled", False)),
        "source_path": kb.get("source_path", ""),
        "top_k": kb.get("top_k", 0),
        "min_score": kb.get("min_score", 0),
        "entry_count": len(entries),
        "category_count": by_category,
        "applies_to_count": by_profile,
    }


@app.post("/api/knowledge/retrieve")
def api_knowledge_retrieve(payload: dict = Body(default={})):
    query = str(payload.get("query", "") or "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="query is required")

    cfg = dict(APP_CONFIG)
    kb_cfg = dict(cfg.get("knowledge_base", {})) if isinstance(cfg.get("knowledge_base", {}), dict) else {}

    top_k_val = payload.get("top_k")
    min_score_val = payload.get("min_score")
    try:
        if top_k_val is not None:
            kb_cfg["top_k"] = max(1, min(int(top_k_val), 10))
    except Exception:
        pass
    try:
        if min_score_val is not None:
            kb_cfg["min_score"] = max(1, int(min_score_val))
    except Exception:
        pass
    cfg["knowledge_base"] = kb_cfg

    hits = retrieve_knowledge(cfg, query_text=query, base_dir=BASE_DIR)
    return {
        "query": query,
        "count": len(hits),
        "hits": hits,
    }


@app.post("/api/knowledge/upload")
def api_knowledge_upload(file: UploadFile = File(...)):
    raw_name = os.path.basename(str(file.filename or "").strip())
    if not raw_name:
        raise HTTPException(status_code=400, detail="filename is required")

    ext = os.path.splitext(raw_name)[1].lower()
    if ext not in KNOWLEDGE_FILE_EXTS:
        raise HTTPException(status_code=400, detail=f"unsupported file type: {ext}")

    ensure_dir(KNOWLEDGE_RAW_DIR)
    saved_name = f"{datetime.now().strftime('%Y%m%d%H%M%S%f')}_{raw_name}"
    save_path = os.path.join(KNOWLEDGE_RAW_DIR, saved_name)
    content = file.file.read()
    with open(save_path, "wb") as f:
        f.write(content)

    return {
        "ok": True,
        "file_name": saved_name,
        "relative_path": os.path.relpath(save_path, BASE_DIR).replace("\\", "/"),
        "size": len(content),
    }


@app.post("/api/knowledge/rebuild")
def api_knowledge_rebuild(payload: dict = Body(default={})):
    input_rel = str(payload.get("input_dir", "data/knowledge_raw") or "data/knowledge_raw").strip()
    output_rel = str(payload.get("output", "configs/knowledge_base.yaml") or "configs/knowledge_base.yaml").strip()
    replace = bool(payload.get("replace", False))

    input_dir = _safe_join_under_base(BASE_DIR, input_rel)
    output_path = _safe_join_under_base(BASE_DIR, output_rel)

    if not os.path.isdir(input_dir):
        raise HTTPException(status_code=400, detail=f"input_dir not found: {input_rel}")

    report = build_kb(
        input_dir=Path(input_dir),
        output_path=Path(output_path),
        keep_existing=not replace,
    )
    report["input_dir"] = os.path.relpath(input_dir, BASE_DIR).replace("\\", "/")
    report["output"] = os.path.relpath(output_path, BASE_DIR).replace("\\", "/")
    return report


@app.get("/api/ai/risk/{pid}")
def api_ai_risk(pid: str):
    df = query_df(
        DB_PATH,
        "SELECT project_id, project_name, risk_score, risk_level, risk_reason, ai_summary FROM projects WHERE project_id = ?",
        [pid],
    )
    if df.empty:
        return {"risk": {}}
    row = df.iloc[0]
    reason_text = str(row.get("risk_reason", "") or "")
    reasons = [s.strip() for s in re.split(r"[锛?锛?銆俔\s*", reason_text) if s.strip()]
    return {
        "risk": {
            "score": float(row.get("risk_score", 0) or 0),
            "level": _map_value(row.get("risk_level", ""), RISK_LEVEL_LABELS),
            "reasons": reasons,
            "summary": row.get("ai_summary", ""),
        }
    }
@app.get("/api/ai/kpi/{pid}")
def api_ai_kpi(pid: str):
    df = query_df(DB_PATH, "SELECT * FROM ai_analysis WHERE project_id = ?", [pid])
    if df.empty:
        return {"kpi": {}, "anomaly": {}}
    row = df.iloc[0]
    kpi = {}
    anomaly = {}
    try:
        kpi = json.loads(row.get("kpi_breakdown", "") or "{}")
    except Exception:
        kpi = {}
    try:
        anomaly = json.loads(row.get("anomaly_detail", "") or "{}")
    except Exception:
        anomaly = {}
    if row.get("ai_summary"):
        kpi["ai_summary"] = row.get("ai_summary")
    kpi = _localize_metrics(kpi, AI_KPI_LABELS)
    anomaly = _localize_metrics(anomaly, AI_ANOMALY_LABELS)
    return {"kpi": kpi, "anomaly": anomaly, "summary": row.get("ai_summary", "")}


@app.get("/api/ai/fusion/{pid}")
def api_ai_fusion(pid: str):
    cfg = APP_CONFIG
    proj = query_df(DB_PATH, "SELECT * FROM projects WHERE project_id = ?", [pid])
    if proj.empty:
        return {"fusion": {}}
    proj_row = proj.iloc[0]
    analysis = query_df(DB_PATH, "SELECT * FROM ai_analysis WHERE project_id = ?", [pid])
    anomaly_score = float(analysis.iloc[0].get("anomaly_score", 0)) if not analysis.empty else 0.0
    perf_score = float(analysis.iloc[0].get("performance_score", 0)) if not analysis.empty else 0.0
    fusion = _resolve_governance_decision(
        pid,
        proj_row,
        _map_value(proj_row.get("risk_level", ""), RISK_LEVEL_LABELS),
        anomaly_score,
        perf_score,
        None,
        DB_PATH,
        cfg,
    )
    return {"fusion": fusion}


@app.post("/api/rule_engine")
def api_rule_engine(payload: dict, request: Request):
    role_val, user_id, _dept_id = _resolve_role(None, request)
    question = str(payload.get("question", "")).strip() or "请给出治理建议"
    project_id = str(payload.get("project_id", "")).strip()
    expense_id = str(payload.get("expense_id", "")).strip()
    require_human_review = bool(payload.get("require_human_review", False))
    workflow_profile = str(payload.get("workflow_profile", "")).strip()
    project_type_override = str(payload.get("project_type", "")).strip()
    cfg = APP_CONFIG
    context = ""
    if expense_id:
        v_df = query_df(DB_PATH, "SELECT expense_id, ai_reasonable FROM voucher WHERE expense_id = ?", [expense_id])
        mm_df = query_df(DB_PATH, "SELECT expense_id, evidence_type, extracted_info FROM multimodal_evidence WHERE expense_id = ?", [expense_id])
        parts = []
        if not v_df.empty:
            counts = v_df["ai_reasonable"].astype(str).str.lower().value_counts().to_dict()
            parts.append(f"voucher_ai_reasonable_counts={counts}")
        if not mm_df.empty:
            types = ",".join(sorted(set(mm_df["evidence_type"].astype(str).tolist())))
            parts.append(f"evidence_types={types}")
        context = "\n".join(parts)
    if not project_id and expense_id:
        p_df = query_df(DB_PATH, "SELECT project_id FROM expense_detail WHERE expense_id = ? LIMIT 1", [expense_id])
        if not p_df.empty:
            project_id = str(p_df.iloc[0].get("project_id", ""))

    workflow_plan = _build_project_workflow_plan(
        project_id,
        cfg,
        profile_id=workflow_profile or None,
        project_type_override=project_type_override or None,
    ) if project_id else {}
    workflow_hint = ""
    workflow_evidence_check = {}
    if workflow_plan.get("exists", False):
        stage_plan = workflow_plan.get("stage_plan", [])
        stage_text = " | ".join([f"{x.get('stage_label', x.get('stage', ''))}({x.get('sla_days', 0)}d)" for x in stage_plan])
        controls_text = ", ".join(workflow_plan.get("required_controls", []))
        voucher_req_text = ", ".join(workflow_plan.get("required_voucher_types", [])) or "none"
        mm_req_text = ", ".join(workflow_plan.get("required_multimodal_types", [])) or "none"
        workflow_hint = (
            f"Workflow profile: {workflow_plan.get('profile_label', '')}; "
            f"Stage SLA: {stage_text}; "
            f"Key controls: {controls_text}; "
            f"Required vouchers: {voucher_req_text}; "
            f"Required multimodal: {mm_req_text}"
        )
        workflow_evidence_check = _workflow_evidence_check(project_id, workflow_plan)
        context = (context + "\n" if context else "") + workflow_hint
        context += (
            f"\nEvidence coverage score={workflow_evidence_check.get('overall_coverage_score', 0)}; "
            f"missing_total={workflow_evidence_check.get('missing_total', 0)}"
        )

    library = _load_rule_library()
    base_result, hit_rules = _evaluate_rule_library(question, context, library)
    ai_result = run_rule_engine(
        question,
        cfg,
        context=context,
        workflow_hint=workflow_hint,
        knowledge_query=f"{question}\n{project_id}\n{expense_id}\n{workflow_profile}\n{project_type_override}",
    )

    result = dict(ai_result) if isinstance(ai_result, dict) else {}
    for field in ("problem", "summary", "steps", "risk_points", "evidence", "suggestion", "missing_materials", "assumptions"):
        if not result.get(field):
            result[field] = base_result.get(field)

    if isinstance(result.get("steps"), list):
        merged_steps = []
        for step in [*(base_result.get("steps") or []), *(result.get("steps") or [])]:
            text = str(step).strip()
            if text and text not in merged_steps:
                merged_steps.append(text)
        result["steps"] = merged_steps

    result["rule_trace"] = base_result.get("rule_trace", {})
    result["library_version"] = library.get("version", "v1.0.0")
    if workflow_plan.get("exists", False):
        result["workflow_profile"] = workflow_plan.get("profile_id", "")
        result["workflow_profile_label"] = workflow_plan.get("profile_label", "")
        result["required_voucher_types"] = workflow_plan.get("required_voucher_types", [])
        result["required_multimodal_types"] = workflow_plan.get("required_multimodal_types", [])
        if workflow_evidence_check:
            result["workflow_evidence_status"] = workflow_evidence_check.get("status", "")

    if hit_rules:
        hit_rows = []
        for hit in hit_rules:
            matched_tokens = hit.get("matched_tokens", hit.get("matched_keywords", [])) or []
            matched_fields = hit.get("matched_fields", []) or []
            explain_parts = []
            if matched_tokens:
                explain_parts.append("关键词命中: " + ",".join([str(x) for x in matched_tokens][:10]))
            if matched_fields:
                explain_parts.append("字段命中: " + ",".join([str(x) for x in matched_fields][:8]))
            explain = "；".join(explain_parts) if explain_parts else "规则关键词命中"
            hit_rows.append(
                {
                    "hit_id": "RH" + datetime.now().strftime("%Y%m%d%H%M%S%f") + str(len(hit_rows)),
                    "rule_id": hit.get("rule_id", ""),
                    "rule_name": hit.get("rule_name", ""),
                    "project_id": project_id,
                    "expense_id": expense_id,
                    "question": question,
                    "matched_keywords": json.dumps(hit.get("matched_keywords", []), ensure_ascii=False),
                    "matched_tokens": json.dumps(matched_tokens, ensure_ascii=False),
                    "matched_fields": json.dumps(matched_fields, ensure_ascii=False),
                    "explain": explain,
                    "severity": hit.get("severity", "medium"),
                    "library_version": library.get("version", "v1.0.0"),
                    "result_summary": str(result.get("summary", "")),
                    "created_at": _now(),
                }
            )
        conn = connect(DB_PATH)
        upsert_table(conn, "rule_hit_log", pd.DataFrame(hit_rows), key_cols=["hit_id"])
        conn.commit()
        conn.close()

    severe_levels = {"high", "red", "critical"}
    has_high_hits = any(str(hit.get("severity", "")).strip().lower() in severe_levels for hit in hit_rules)
    human_review_required = require_human_review or has_high_hits
    review_task = None
    if human_review_required:
        created = _create_rule_review_task(
            question=question,
            context=context,
            project_id=project_id,
            expense_id=expense_id,
            result=result,
            created_role=role_val,
            created_by=user_id,
            model=cfg.get("rule_engine", {}).get("model", ""),
            library_version=library.get("version", "v1.0.0"),
        )
        review_task = {
            "review_id": created.get("review_id", ""),
            "review_status": created.get("review_status", "pending"),
            "legal_basis": created.get("legal_basis", PIPL_LEGAL_BASIS),
            "pii_masked": bool(created.get("pii_masked", 0)),
        }
        _record_action(
            actor_role=role_val,
            action="create_rule_review_task",
            target_type="rule_review_task",
            target_id=created.get("review_id", ""),
            note=f"规则引擎结果进入人工复核，project={project_id}, expense={expense_id}",
        )

    return {
        "result": result,
        "hits_logged": len(hit_rules),
        "human_review_required": human_review_required,
        "review_task": review_task,
        "workflow_plan": workflow_plan if workflow_plan.get("exists", False) else {},
        "workflow_evidence_check": workflow_evidence_check if workflow_plan.get("exists", False) else {},
    }


@app.get("/api/rule_engine/review_tasks")
def api_rule_review_tasks(
    request: Request,
    role: Optional[str] = None,
    status: Optional[str] = None,
    project_id: Optional[str] = None,
    limit: int = 100,
):
    role_val, user_id, dept_id = _resolve_role(role, request)
    limit = max(1, min(int(limit), 500))

    sql = "SELECT * FROM rule_review_task"
    clauses: list[str] = []
    params: list[object] = []

    if status:
        clauses.append("review_status = ?")
        params.append(str(status).strip())

    if project_id:
        clauses.append("project_id = ?")
        params.append(str(project_id).strip())

    if role_val != "auditor":
        allowed_ids = _scoped_project_ids(role_val, user_id, dept_id, project_id=project_id)
        if not allowed_ids:
            return {"tasks": []}
        placeholders = ",".join(["?"] * len(allowed_ids))
        clauses.append(f"project_id IN ({placeholders})")
        params.extend(allowed_ids)

    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY created_at DESC"

    df = query_df(DB_PATH, sql, params)
    if df.empty:
        return {"tasks": []}
    rows = []
    for row in df.head(limit).fillna("").to_dict(orient="records"):
        rows.append(_review_row_to_response(row, role_val))
    return {"tasks": rows}


@app.get("/api/rule_engine/review_tasks/{review_id}")
def api_rule_review_task_detail(review_id: str, request: Request, role: Optional[str] = None):
    role_val, user_id, dept_id = _resolve_role(role, request)
    df = query_df(DB_PATH, "SELECT * FROM rule_review_task WHERE review_id = ? LIMIT 1", [review_id])
    if df.empty:
        raise HTTPException(status_code=404, detail="review task not found")
    row = df.fillna("").to_dict(orient="records")[0]
    if role_val != "auditor":
        pid = str(row.get("project_id", "")).strip()
        allowed = set(_scoped_project_ids(role_val, user_id, dept_id, project_id=pid))
        if pid not in allowed:
            raise HTTPException(status_code=403, detail="forbidden")
    return {"task": _review_row_to_response(row, role_val)}


@app.post("/api/rule_engine/review_tasks/{review_id}/decision")
def api_rule_review_task_decision(review_id: str, payload: dict, request: Request, role: Optional[str] = None):
    role_val, user_id, _dept_id = _resolve_role(role, request)
    if role_val not in ("auditor", "dean"):
        raise HTTPException(status_code=403, detail="Only auditor/dean can review AI decisions")

    decision = str(payload.get("decision", "")).strip().lower()
    if decision not in REVIEW_STATUS_MAP:
        raise HTTPException(status_code=400, detail="decision must be approve/reject/override")

    row_df = query_df(DB_PATH, "SELECT * FROM rule_review_task WHERE review_id = ? LIMIT 1", [review_id])
    if row_df.empty:
        raise HTTPException(status_code=404, detail="review task not found")
    row = row_df.fillna("").to_dict(orient="records")[0]

    final_result = payload.get("final_result")
    final_result_json = str(row.get("ai_result_json", ""))
    if decision == "override":
        if not isinstance(final_result, dict):
            raise HTTPException(status_code=400, detail="final_result(dict) is required when decision=override")
        final_result_json = _to_json_text(final_result)
    elif isinstance(final_result, dict):
        final_result_json = _to_json_text(final_result)

    review_note = _mask_pii_text(str(payload.get("review_note", "")).strip())
    review_status = REVIEW_STATUS_MAP.get(decision, "pending")
    reviewer_id = _anonymize_identifier(user_id or payload.get("reviewer_id", ""))

    conn = connect(DB_PATH)
    conn.execute(
        """
        UPDATE rule_review_task
        SET review_status = ?, review_decision = ?, final_result_json = ?, review_note = ?,
            reviewer_id = ?, reviewer_role = ?, reviewed_at = ?
        WHERE review_id = ?
        """,
        (review_status, decision, final_result_json, review_note, reviewer_id, role_val, _now(), review_id),
    )
    conn.commit()
    conn.close()

    _record_action(
        actor_role=role_val,
        action="decide_rule_review_task",
        target_type="rule_review_task",
        target_id=review_id,
        note=f"decision={decision}",
        before_snapshot={"review_status": row.get("review_status", "pending")},
        after_snapshot={"review_status": review_status},
    )

    latest = query_df(DB_PATH, "SELECT * FROM rule_review_task WHERE review_id = ? LIMIT 1", [review_id])
    return {"ok": True, "task": _review_row_to_response(latest.fillna("").to_dict(orient="records")[0], role_val)}

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "api_server:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        reload=os.getenv("UVICORN_RELOAD", "0") in ("1", "true", "True"),
    )

