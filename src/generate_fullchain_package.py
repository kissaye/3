"""
Generate a full-chain demo data package from projects_varied_risk_demo.csv.

Output directory (default):
  data/fullchain_package_v2

Generated tables:
  - projects
  - budget_total
  - budget_item
  - expense_detail
  - voucher
  - multimodal_evidence
  - evidence_structured
  - audit_hash
  - audit_chain_event
  - project_approval_note
  - rule_hit_log
  - ai_analysis
  - execution_rate
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Tuple

import pandas as pd


NOW_STR = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
NOW_DATE = datetime.now().date()


TYPE_BUDGET_RANGE = {
    "research": (800000.0, 2200000.0),
    "teaching": (300000.0, 1200000.0),
    "innovation": (150000.0, 800000.0),
    "other": (220000.0, 1000000.0),
}

CATS = ["personnel", "equipment", "travel", "meeting", "office"]

TYPE_CAT_WEIGHTS = {
    "research": {"personnel": 0.25, "equipment": 0.30, "travel": 0.14, "meeting": 0.11, "office": 0.20},
    "teaching": {"personnel": 0.32, "equipment": 0.24, "travel": 0.10, "meeting": 0.14, "office": 0.20},
    "innovation": {"personnel": 0.24, "equipment": 0.22, "travel": 0.18, "meeting": 0.16, "office": 0.20},
    "other": {"personnel": 0.28, "equipment": 0.20, "travel": 0.14, "meeting": 0.14, "office": 0.24},
}

RISK_PROFILE = {
    "low": {
        "expense_count": (4, 6),
        "exec_ratio": (0.78, 1.05),
        "voucher_cov": (0.88, 1.00),
        "mm_cov": (0.80, 0.96),
        "rule_hit_count": (0, 1),
        "anomaly": (24.0, 42.0),
        "performance": (76.0, 92.0),
        "adjust_ratio": (-0.02, 0.05),
    },
    "medium": {
        "expense_count": (5, 7),
        "exec_ratio": (0.60, 1.22),
        "voucher_cov": (0.62, 0.84),
        "mm_cov": (0.56, 0.80),
        "rule_hit_count": (1, 3),
        "anomaly": (48.0, 69.0),
        "performance": (56.0, 78.0),
        "adjust_ratio": (-0.05, 0.08),
    },
    "high": {
        "expense_count": (6, 9),
        "exec_ratio": (0.20, 1.45),
        "voucher_cov": (0.34, 0.62),
        "mm_cov": (0.36, 0.66),
        "rule_hit_count": (3, 6),
        "anomaly": (72.0, 94.0),
        "performance": (35.0, 62.0),
        "adjust_ratio": (-0.06, 0.12),
    },
}

PAYEES = {
    "personnel": ["劳务服务中心", "专家咨询团队", "研究助理组"],
    "equipment": ["先进仪器有限公司", "教学设备供应商", "实验平台厂商"],
    "travel": ["差旅服务平台", "会务交通代理", "国际交流服务商"],
    "meeting": ["会议场馆中心", "学术论坛会务组", "活动执行团队"],
    "office": ["办公耗材供应商", "云服务平台", "文档管理服务商"],
}

RULE_SEVERITY = {
    "R_EXECUTION_DEVIATION": "medium",
    "R_VOUCHER_INTEGRITY": "high",
    "R_MULTIMODAL_CONSISTENCY": "medium",
    "R_EXECUTION_PROGRESS_MISMATCH": "high",
    "R_AMOUNT_APPROVAL_TIER": "high",
    "R_COST_CATEGORY_REDLINE": "medium",
    "R_DYNAMIC_SIGMA_ANOMALY": "medium",
    "R_CHAIN_INTEGRITY": "high",
}

RULE_POOL_BY_RISK = {
    "low": ["R_EXECUTION_DEVIATION", "R_MULTIMODAL_CONSISTENCY"],
    "medium": ["R_EXECUTION_DEVIATION", "R_MULTIMODAL_CONSISTENCY", "R_COST_CATEGORY_REDLINE", "R_DYNAMIC_SIGMA_ANOMALY"],
    "high": [
        "R_EXECUTION_PROGRESS_MISMATCH",
        "R_VOUCHER_INTEGRITY",
        "R_MULTIMODAL_CONSISTENCY",
        "R_AMOUNT_APPROVAL_TIER",
        "R_COST_CATEGORY_REDLINE",
        "R_DYNAMIC_SIGMA_ANOMALY",
        "R_CHAIN_INTEGRITY",
    ],
}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _parse_date(text: str, fallback: datetime) -> datetime:
    raw = str(text or "").strip()
    if not raw:
        return fallback
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(raw, fmt)
        except Exception:
            continue
    return fallback


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _rand_date_between(rng: random.Random, start: datetime, end: datetime) -> datetime:
    if end <= start:
        return start
    sec = int((end - start).total_seconds())
    return start + timedelta(seconds=rng.randint(0, max(sec, 1)))


def _fmt_dt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _fmt_date(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d")


def _dirichlet_like(rng: random.Random, n: int) -> List[float]:
    vals = [max(rng.random(), 1e-6) for _ in range(n)]
    s = sum(vals)
    return [v / s for v in vals]


@dataclass
class Seq:
    value: int = 1

    def next(self, prefix: str, width: int = 6) -> str:
        out = f"{prefix}{self.value:0{width}d}"
        self.value += 1
        return out


def _execution_anomaly_reason(
    overall_rate: float,
    progress_ratio: float | None,
    equipment_rate: float,
) -> str:
    reasons: List[str] = []
    deviation = abs(overall_rate - 1.0)
    if deviation >= 0.30:
        reasons.append("budget_deviation_red")
    elif deviation >= 0.15:
        reasons.append("budget_deviation_yellow")
    if equipment_rate > 1.10:
        reasons.append("equipment_overrun_red")
    if progress_ratio is not None:
        if progress_ratio >= 0.75 and overall_rate < 0.30:
            reasons.append("late_stage_lagging")
        if progress_ratio < 0.50 and overall_rate > 0.90:
            reasons.append("early_spending_spike")
        if abs(overall_rate - progress_ratio) >= 0.20:
            reasons.append("progress_execution_gap")
    return ";".join(reasons)


def build_package(input_projects: Path, out_dir: Path, seed: int = 20260304) -> Dict[str, int]:
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)

    projects = pd.read_csv(input_projects, encoding="utf-8-sig")
    projects = projects.fillna("")

    seq_budget = Seq(1)
    seq_budget_item = Seq(1)
    seq_expense = Seq(1)
    seq_voucher = Seq(1)
    seq_mm = Seq(1)
    seq_struct = Seq(1)
    seq_chain_event = Seq(1)
    seq_note = Seq(1)
    seq_rule_hit = Seq(1)
    seq_analysis = Seq(1)

    rows_projects: List[dict] = []
    rows_budget_total: List[dict] = []
    rows_budget_item: List[dict] = []
    rows_expense: List[dict] = []
    rows_voucher: List[dict] = []
    rows_mm: List[dict] = []
    rows_struct: List[dict] = []
    rows_hash: List[dict] = []
    rows_chain: List[dict] = []
    rows_note: List[dict] = []
    rows_rule: List[dict] = []
    rows_analysis: List[dict] = []
    rows_exec: List[dict] = []

    for _, p in projects.iterrows():
        pid = str(p.get("project_id", "")).strip()
        if not pid:
            continue
        ptype = str(p.get("project_type", "research") or "research").strip().lower()
        if ptype not in TYPE_BUDGET_RANGE:
            ptype = "other"
        risk = str(p.get("risk_level", "medium") or "medium").strip().lower()
        if risk not in RISK_PROFILE:
            risk = "medium"
        profile = RISK_PROFILE[risk]

        start_dt = _parse_date(str(p.get("start_date", "")), datetime(2026, 1, 1))
        end_dt = _parse_date(str(p.get("end_date", "")), start_dt + timedelta(days=270))
        if end_dt <= start_dt:
            end_dt = start_dt + timedelta(days=180)

        budget_lo, budget_hi = TYPE_BUDGET_RANGE[ptype]
        base_budget = round(rng.uniform(budget_lo, budget_hi), 2)
        adjust_ratio = round(rng.uniform(*profile["adjust_ratio"]), 4)
        adjust_budget = round(base_budget * adjust_ratio, 2)
        approved_budget = round(max(base_budget + adjust_budget, 1.0), 2)
        approval_date = _fmt_date(start_dt + timedelta(days=rng.randint(0, 20)))

        budget_id = seq_budget.next("BFC", 4)
        rows_budget_total.append(
            {
                "budget_id": budget_id,
                "project_id": pid,
                "base_budget_total": base_budget,
                "adjustment_ratio": adjust_ratio,
                "adjust_budget": adjust_budget,
                "approved_budget_total": approved_budget,
                "approval_date": approval_date,
                "adjust_reason": "年度策略调整",
                "adjust_date": approval_date,
            }
        )

        base_w = dict(TYPE_CAT_WEIGHTS.get(ptype, TYPE_CAT_WEIGHTS["other"]))
        if risk == "high":
            base_w["equipment"] += 0.04
            base_w["travel"] += 0.02
            base_w["office"] -= 0.03
            base_w["personnel"] -= 0.03
        elif risk == "low":
            base_w["personnel"] += 0.02
            base_w["office"] += 0.01
            base_w["travel"] -= 0.01
            base_w["meeting"] -= 0.02

        cat_weights = {}
        for c in CATS:
            jitter = rng.uniform(0.92, 1.08)
            cat_weights[c] = max(base_w[c] * jitter, 0.02)
        total_w = sum(cat_weights.values())
        for c in CATS:
            cat_weights[c] /= total_w

        budget_by_cat: Dict[str, float] = {}
        for c in CATS:
            amt = round(approved_budget * cat_weights[c], 2)
            budget_by_cat[c] = amt
            rows_budget_item.append(
                {
                    "budget_item_id": seq_budget_item.next("BIFC", 6),
                    "budget_id": budget_id,
                    "cost_category": c,
                    "base_amount": round(base_budget * cat_weights[c], 2),
                    "approved_amount": amt,
                    "calc_formula": "auto_weighted_by_type_and_risk",
                    "data_source": "fullchain_package_v2",
                }
            )

        expense_n = rng.randint(*profile["expense_count"])
        exec_ratio = rng.uniform(*profile["exec_ratio"])
        expense_target = round(approved_budget * exec_ratio, 2)
        parts = _dirichlet_like(rng, expense_n)

        cat_choices = CATS[:]
        cat_probs = [cat_weights[c] for c in cat_choices]
        sum_prob = sum(cat_probs)
        cat_probs = [x / sum_prob for x in cat_probs]

        voucher_cov = rng.uniform(*profile["voucher_cov"])
        mm_cov = rng.uniform(*profile["mm_cov"])

        expense_ids_for_project: List[str] = []
        voucher_by_expense: Dict[str, List[str]] = {}
        mm_by_expense: Dict[str, List[str]] = {}
        mm_feature_by_expense: Dict[str, List[str]] = {}

        if risk == "high":
            # Force one spike month for more visible graph/rule contrast.
            spike_month = start_dt + timedelta(days=rng.randint(20, 120))
        else:
            spike_month = None

        for idx, part in enumerate(parts):
            eid = seq_expense.next("EFC", 7)
            expense_ids_for_project.append(eid)
            cat = rng.choices(cat_choices, weights=cat_probs, k=1)[0]
            amount = round(expense_target * part * rng.uniform(0.86, 1.18), 2)
            amount = max(amount, 5000.0)

            if risk == "high" and idx == 0 and cat == "equipment":
                amount = round(amount * rng.uniform(1.6, 2.2), 2)

            exp_dt = _rand_date_between(rng, start_dt, end_dt)
            if spike_month and idx in (0, 1):
                exp_dt = spike_month + timedelta(days=rng.randint(0, 3))

            status = "valid"
            if risk == "medium" and rng.random() < 0.12:
                status = "adjusted"
            if risk == "high" and rng.random() < 0.10:
                status = "reversed"

            rows_expense.append(
                {
                    "expense_id": eid,
                    "project_id": pid,
                    "cost_category": cat,
                    "amount": amount,
                    "expense_date": _fmt_date(exp_dt),
                    "payee": rng.choice(PAYEES[cat]),
                    "pay_method": rng.choice(["bank", "card", "manual"]),
                    "budget_item_id": next((x["budget_item_id"] for x in rows_budget_item if x["budget_id"] == budget_id and x["cost_category"] == cat), "manual"),
                    "status": status,
                    "change_doc_id": "",
                }
            )

            # Voucher coverage
            has_voucher = rng.random() < voucher_cov
            if has_voucher:
                vc = 1 if rng.random() < 0.85 else 2
                voucher_by_expense[eid] = []
                for _ in range(vc):
                    vid = seq_voucher.next("VFC", 7)
                    fh = _sha(f"{vid}|{eid}|voucher")
                    voucher_by_expense[eid].append(fh)
                    rows_voucher.append(
                        {
                            "voucher_id": vid,
                            "expense_id": eid,
                            "voucher_type": rng.choice(["invoice", "approval", "bank_record"]),
                            "file_hash": fh,
                            "file_path": f"/voucher/{eid}/{vid}.pdf",
                            "issue_date": _fmt_date(exp_dt + timedelta(days=rng.randint(0, 7))),
                            "amount": round(amount * rng.uniform(0.93, 1.05), 2),
                            "ai_raw": "",
                            "ai_items": "",
                            "ai_total": "",
                            "ai_reasonable": "yes" if risk == "low" else rng.choice(["yes", "unknown", "no"]),
                            "ai_reason": "",
                        }
                    )

            # Multimodal coverage
            has_mm = rng.random() < mm_cov
            if has_mm:
                ec = 1 if rng.random() < 0.70 else 2
                mm_by_expense[eid] = []
                mm_feature_by_expense[eid] = []
                for _ in range(ec):
                    mmid = seq_mm.next("MMFC", 7)
                    mm_by_expense[eid].append(mmid)
                    etype = rng.choices(["image", "audio", "text"], weights=[0.55, 0.28, 0.17], k=1)[0]
                    conf_base = {"low": 0.86, "medium": 0.75, "high": 0.61}[risk]
                    confidence = _clamp(rng.normalvariate(conf_base, 0.12), 0.35, 0.99)

                    keywords = []
                    scene = ""
                    transcript = ""
                    people_count = None
                    if etype == "image":
                        scene = rng.choice(["lab", "meeting_room", "classroom", "office", "travel_site"])
                        people_count = rng.randint(2, 38)
                        keywords = [scene, rng.choice(["活动", "验收", "讨论", "评审"])]
                    elif etype == "audio":
                        transcript = rng.choice(
                            [
                                "会议确认采购执行与预算调整计划。",
                                "讨论报销进度和审计复核节点。",
                                "说明阶段性成果与差旅安排。",
                            ]
                        )
                        keywords = [rng.choice(["采购", "报销", "审计", "整改"]), rng.choice(["预算", "执行", "核验"])]
                    else:
                        keywords = [rng.choice(["项目总结", "凭证说明", "风险说明", "阶段报告"])]

                    extracted = {
                        "scene": scene,
                        "people_count": people_count,
                        "transcript": transcript,
                        "keywords": keywords,
                    }
                    feature_hash = _sha(f"{mmid}|{eid}|{json.dumps(extracted, ensure_ascii=False, sort_keys=True)}")
                    mm_feature_by_expense[eid].append(feature_hash)
                    rows_mm.append(
                        {
                            "evidence_id": mmid,
                            "expense_id": eid,
                            "evidence_type": etype,
                            "feature_hash": feature_hash,
                            "extracted_info": json.dumps(extracted, ensure_ascii=False),
                            "confidence": round(float(confidence), 4),
                            "ai_summary": "自动提取证据信息",
                        }
                    )
                    created_dt = exp_dt + timedelta(days=rng.randint(0, 5), hours=rng.randint(0, 20))
                    rows_struct.append(
                        {
                            "structured_id": seq_struct.next("STFC", 7),
                            "evidence_id": mmid,
                            "expense_id": eid,
                            "project_id": pid,
                            "evidence_type": etype,
                            "scene_label": scene,
                            "people_count": people_count if people_count is not None else "",
                            "transcript": transcript,
                            "keywords_json": json.dumps(keywords, ensure_ascii=False),
                            "confidence": round(float(confidence), 4),
                            "source": "generated_fullchain_v2",
                            "created_at": _fmt_dt(created_dt),
                        }
                    )

        # Build chain/hash per expense
        for eid in expense_ids_for_project:
            v_hash_list = voucher_by_expense.get(eid, [])
            m_hash_list = mm_feature_by_expense.get(eid, [])
            voucher_hash = _sha("|".join(v_hash_list)) if v_hash_list else ""
            multimodal_hash = _sha("|".join(m_hash_list)) if m_hash_list else ""

            if not voucher_hash and not multimodal_hash and rng.random() < 0.5:
                continue

            chain_dt = _rand_date_between(rng, start_dt, end_dt)
            tx_id = "SIMTX_" + _sha(f"{eid}|{pid}|{_fmt_dt(chain_dt)}")[:24]
            rows_hash.append(
                {
                    "proof_id": f"AH::{eid}",
                    "expense_id": eid,
                    "voucher_hash": voucher_hash,
                    "multimodal_hash": multimodal_hash,
                    "chain_time": _fmt_dt(chain_dt),
                    "chain_tx_id": tx_id,
                }
            )

            event_count = 3 if (voucher_hash and multimodal_hash) else 2
            prev = ""
            for h in range(1, event_count + 1):
                source = ["expense_append", "voucher_upload", "multimodal_upload"][h - 1 if h <= 3 else 0]
                e_time = chain_dt + timedelta(minutes=h * 3)
                payload = {"expense_id": eid, "project_id": pid, "source": source, "step": h}
                payload_json = json.dumps(payload, ensure_ascii=False, sort_keys=True)
                payload_hash = _sha(payload_json)
                raw_block = f"{eid}|{h}|{prev}|{payload_hash}|{voucher_hash}|{multimodal_hash}|{_fmt_dt(e_time)}|{source}"
                block_hash = _sha(raw_block)
                rows_chain.append(
                    {
                        "event_id": seq_chain_event.next("CHFC", 7),
                        "expense_id": eid,
                        "project_id": pid,
                        "source": source,
                        "payload_json": payload_json,
                        "payload_hash": payload_hash,
                        "voucher_hash": voucher_hash,
                        "multimodal_hash": multimodal_hash,
                        "prev_block_hash": prev,
                        "block_hash": block_hash,
                        "block_height": h,
                        "chain_time": _fmt_dt(e_time),
                        "chain_tx_id": "SIMTX_" + _sha(block_hash)[:24],
                        "actor_role": rng.choice(["owner", "dean", "auditor"]),
                        "created_at": _fmt_dt(e_time),
                    }
                )
                prev = block_hash

        # Approval notes and rule hits
        note_count = 0
        if risk == "high":
            note_count = rng.randint(2, 4)
        elif risk == "medium":
            note_count = rng.randint(1, 2)
        elif rng.random() < 0.35:
            note_count = 1

        for _ in range(note_count):
            stage = rng.choice(["approval", "rectification", "closed"])
            decision = rng.choice(["pass", "need_upgrade", "rectify", "comment"])
            rows_note.append(
                {
                    "note_id": seq_note.next("NFC", 7),
                    "project_id": pid,
                    "stage": stage,
                    "decision": decision,
                    "note": f"{stage}阶段记录：{decision}",
                    "actor_id": rng.choice(["auditor_demo", "dean_demo", "teacher_001"]),
                    "actor_role": rng.choice(["auditor", "dean", "owner"]),
                    "created_at": _fmt_dt(_rand_date_between(rng, start_dt, end_dt)),
                }
            )

        hit_lo, hit_hi = profile["rule_hit_count"]
        hit_n = rng.randint(hit_lo, hit_hi)
        rule_pool = RULE_POOL_BY_RISK[risk]
        for _ in range(hit_n):
            rid = rng.choice(rule_pool)
            severity = RULE_SEVERITY[rid]
            expense_ref = rng.choice(expense_ids_for_project) if expense_ids_for_project else ""
            rows_rule.append(
                {
                    "hit_id": seq_rule_hit.next("RHFC", 7),
                    "rule_id": rid,
                    "rule_name": rid,
                    "project_id": pid,
                    "expense_id": expense_ref,
                    "question": "自动生成的风险核验问题",
                    "matched_keywords": "budget,execution,evidence",
                    "severity": severity,
                    "library_version": "v1.2.0",
                    "result_summary": f"{rid} triggered",
                    "created_at": _fmt_dt(_rand_date_between(rng, start_dt, end_dt)),
                }
            )

        # AI analysis
        missing_v = 1.0 - (len(voucher_by_expense) / max(len(expense_ids_for_project), 1))
        missing_m = 1.0 - (len(mm_by_expense) / max(len(expense_ids_for_project), 1))
        anomaly_score = _clamp(rng.uniform(*profile["anomaly"]) + missing_v * 18 + missing_m * 14, 0.0, 99.0)
        performance_score = _clamp(rng.uniform(*profile["performance"]) - missing_v * 10 - missing_m * 8, 0.0, 99.0)

        rows_analysis.append(
            {
                "analysis_id": seq_analysis.next("AIFC", 7),
                "project_id": pid,
                "forecast_budget": round(approved_budget * rng.uniform(0.94, 1.16), 2),
                "anomaly_score": round(anomaly_score, 2),
                "performance_score": round(performance_score, 2),
                "suggestion": "按规则命中结果执行整改与复核",
                "ai_summary": f"风险{risk}，建议重点关注证据完整性与执行偏离",
                "kpi_breakdown": json.dumps(
                    {
                        "economic": round(rng.uniform(58, 92), 2),
                        "efficiency": round(rng.uniform(52, 90), 2),
                        "effectiveness": round(rng.uniform(50, 88), 2),
                        "strategic": round(rng.uniform(56, 93), 2),
                        "validity_ratio": round(1.0 - (missing_v * 0.6 + missing_m * 0.4), 4),
                        "missing_voucher_ratio": round(missing_v, 4),
                        "missing_multimodal_ratio": round(missing_m, 4),
                    },
                    ensure_ascii=False,
                ),
                "anomaly_detail": json.dumps(
                    {
                        "exec_dev": round(abs(exec_ratio - 1.0), 4),
                        "missing_voucher_ratio": round(missing_v, 4),
                        "missing_multimodal_ratio": round(missing_m, 4),
                        "latest_spend": round(expense_target * rng.uniform(0.18, 0.33), 2),
                        "spend_z": round(rng.uniform(0.5, 3.8), 2),
                    },
                    ensure_ascii=False,
                ),
                "created_at": NOW_STR,
            }
        )

        # Execution rate
        valid_expenses = [x for x in rows_expense if x["project_id"] == pid and x["status"] == "valid"]
        spend_by_cat = {c: 0.0 for c in CATS}
        for e in valid_expenses:
            spend_by_cat[e["cost_category"]] = spend_by_cat.get(e["cost_category"], 0.0) + float(e["amount"])
        total_valid = sum(spend_by_cat.values())
        overall_rate = total_valid / approved_budget if approved_budget > 0 else 0.0

        progress_ratio = None
        total_days = (end_dt.date() - start_dt.date()).days
        if total_days > 0:
            passed_days = (NOW_DATE - start_dt.date()).days
            progress_ratio = _clamp(passed_days / total_days, 0.0, 1.0)

        equipment_rate = spend_by_cat.get("equipment", 0.0) / max(budget_by_cat.get("equipment", 1.0), 1.0)
        overall_reason = _execution_anomaly_reason(overall_rate, progress_ratio, equipment_rate)

        for c in CATS:
            budget_amt = float(budget_by_cat.get(c, 0.0))
            valid_amt = float(spend_by_cat.get(c, 0.0))
            rate = valid_amt / budget_amt if budget_amt > 0 else 0.0
            status = "normal" if 0.70 <= rate <= 1.20 else "warning"
            reason = ""
            if c == "equipment" and rate > 1.10:
                reason = "equipment_overrun_red"
            rows_exec.append(
                {
                    "stat_id": f"ER::{pid}::{c}",
                    "project_id": pid,
                    "cost_category": c,
                    "period_type": "project",
                    "period_start": "",
                    "period_end": "",
                    "budget_amount": round(budget_amt, 2),
                    "valid_expense": round(valid_amt, 2),
                    "execution_rate": round(rate, 4),
                    "status": status,
                    "anomaly_reason": reason,
                }
            )
        rows_exec.append(
            {
                "stat_id": f"ER::{pid}::overall",
                "project_id": pid,
                "cost_category": "overall",
                "period_type": "project",
                "period_start": "",
                "period_end": "",
                "budget_amount": round(approved_budget, 2),
                "valid_expense": round(total_valid, 2),
                "execution_rate": round(overall_rate, 4),
                "status": "normal" if 0.80 <= overall_rate <= 1.10 and not overall_reason else "warning",
                "anomaly_reason": overall_reason,
            }
        )

        # Project row
        rows_projects.append(
            {
                "project_id": pid,
                "project_name": str(p.get("project_name", "")),
                "project_type": ptype,
                "dept_id": str(p.get("dept_id", "")),
                "leader_id": str(p.get("leader_id", "")),
                "start_date": _fmt_date(start_dt),
                "end_date": _fmt_date(end_dt),
                "risk_level": risk,
                "risk_score": float(p.get("risk_score", 0) or 0),
                "risk_reason": str(p.get("risk_reason", "")),
                "ai_summary": str(p.get("ai_summary", "")),
                "status": str(p.get("status", "ongoing") or "ongoing"),
                "note": str(p.get("note", "")),
            }
        )

    # Write CSVs
    table_map = {
        "projects": rows_projects,
        "budget_total": rows_budget_total,
        "budget_item": rows_budget_item,
        "expense_detail": rows_expense,
        "voucher": rows_voucher,
        "multimodal_evidence": rows_mm,
        "evidence_structured": rows_struct,
        "audit_hash": rows_hash,
        "audit_chain_event": rows_chain,
        "project_approval_note": rows_note,
        "rule_hit_log": rows_rule,
        "ai_analysis": rows_analysis,
        "execution_rate": rows_exec,
    }
    counts = {}
    for table, rows in table_map.items():
        df = pd.DataFrame(rows)
        out_path = out_dir / f"{table}.csv"
        df.to_csv(out_path, index=False, encoding="utf-8-sig")
        counts[table] = int(len(df))

    manifest = {
        "generated_at": NOW_STR,
        "source_projects": str(input_projects),
        "output_dir": str(out_dir),
        "seed": seed,
        "tables": counts,
        "import_order": [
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
        ],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return counts


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="data/projects_varied_risk_demo.csv", help="source project csv")
    ap.add_argument("--out-dir", default="data/fullchain_package_v2", help="output package directory")
    ap.add_argument("--seed", type=int, default=20260304, help="random seed")
    args = ap.parse_args()

    input_path = Path(args.input)
    out_dir = Path(args.out_dir)
    if not input_path.exists():
        raise FileNotFoundError(f"input not found: {input_path}")

    counts = build_package(input_path, out_dir, seed=args.seed)
    print("Full-chain package generated:")
    for k, v in counts.items():
        print(f"  {k}: {v}")
    print(f"Output: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

