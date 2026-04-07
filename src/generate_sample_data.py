"""
Generate sample data for Phase 1.
Outputs CSV files into /data so you can inspect and test quickly.
"""
from __future__ import annotations

import os
import random
from datetime import date
from typing import Dict, List

import pandas as pd

from utils import ensure_dir, hash_text, load_config, rand_date, save_csv, weighted_choice


class IdGen:
    # Simple incremental ID generator to avoid collisions
    def __init__(self) -> None:
        self.counters = {}

    def next(self, prefix: str) -> str:
        self.counters[prefix] = self.counters.get(prefix, 0) + 1
        return f"{prefix}{self.counters[prefix]:06d}"


def build_projects(n: int, config: Dict, ids: IdGen) -> List[Dict]:
    # Generate mock project records based on configured distributions
    type_dist = config["project"]["type_distribution"]
    risk_dist = config["project"]["risk_distribution"]
    status_dist = config["project"]["status_distribution"]

    project_types = list(type_dist.keys())
    type_weights = list(type_dist.values())
    risk_levels = list(risk_dist.keys())
    risk_weights = list(risk_dist.values())
    status_pool = list(status_dist.keys())
    status_weights = list(status_dist.values())

    projects = []
    for i in range(1, n + 1):
        p_type = weighted_choice(project_types, type_weights)
        p_risk = weighted_choice(risk_levels, risk_weights)
        p_status = weighted_choice(status_pool, status_weights)
        start = date(2025, random.randint(1, 6), random.randint(1, 28))
        end = date(2026, random.randint(7, 12), random.randint(1, 28))

        projects.append(
            {
                "project_id": ids.next("P"),
                "project_name": f"Project {i}",
                "project_type": p_type,
                "dept_id": f"D{random.randint(1, 8):03d}",
                "leader_id": f"L{random.randint(1, 30):03d}",
                "start_date": start,
                "end_date": end,
                "risk_level": p_risk,
                "status": p_status,
            }
        )

    return projects


def build_budget_items(project_id: str, budget_id: str, ids: IdGen) -> List[Dict]:
    # Base budgets for each cost category
    categories = ["personnel", "equipment", "travel", "meeting", "office"]
    base_amounts = {
        "personnel": random.randint(60000, 140000),
        "equipment": random.randint(40000, 120000),
        "travel": random.randint(8000, 30000),
        "meeting": random.randint(5000, 25000),
        "office": random.randint(3000, 12000),
    }

    formula_map = {
        "personnel": "固定薪酬×月数 + 临时劳务×工作量",
        "equipment": "单价×数量 + 运输费 + 安装调试费",
        "travel": "人数×天数×标准 + 往返交通费",
        "meeting": "人数×天数×(场地+物料+餐饮)+咨询费",
        "office": "周期(月)×人均标准×人数",
    }

    source_map = {
        "personnel": "人事标准/历史项目",
        "equipment": "采购清单/供应商报价",
        "travel": "差旅标准/历史记录",
        "meeting": "场地报价/专家标准",
        "office": "后勤标准/历史均值",
    }

    items = []
    for idx, cat in enumerate(categories, start=1):
        base_amount = base_amounts[cat]
        items.append(
            {
                "budget_item_id": ids.next("BI"),
                "budget_id": budget_id,
                "cost_category": cat,
                "base_amount": base_amount,
                "approved_amount": base_amount,
                "calc_formula": formula_map[cat],
                "data_source": source_map[cat],
            }
        )

    return items


def build_budget_totals(projects: List[Dict], config: Dict, ids: IdGen) -> List[Dict]:
    # Project-level budget totals (base + adjustment)
    totals = []
    base_ranges = config["budget"]["base_budget_range"]
    ratio_map = config["budget"]["adjustment_ratio"]

    for i, p in enumerate(projects, start=1):
        budget_id = ids.next("B")
        b_min, b_max = base_ranges.get(p["project_type"], base_ranges["other"])
        base_total = random.randint(b_min, b_max)

        ratio = ratio_map.get(p["project_type"], ratio_map["other"])
        if p["risk_level"] == "high":
            ratio = max(ratio, 0.10)

        adjust_budget = round(base_total * ratio, 2)
        approved = round(base_total + adjust_budget, 2)

        totals.append(
            {
                "budget_id": budget_id,
                "project_id": p["project_id"],
                "base_budget_total": base_total,
                "adjustment_ratio": ratio,
                "adjust_budget": adjust_budget,
                "approved_budget_total": approved,
                "approval_date": date(2025, 12, random.randint(1, 28)),
                "adjust_reason": "",
                "adjust_date": "",
            }
        )

    return totals


def build_expenses(budget_items: List[Dict], project_id: str, config: Dict, ids: IdGen) -> List[Dict]:
    # Create expense records for each budget item
    count_min, count_max = config["expenses"]["item_expense_count"]
    ratio_min, ratio_max = config["expenses"]["item_expense_ratio"]

    expenses = []
    for item in budget_items:
        count = random.randint(count_min, count_max)
        approved = item["approved_amount"]
        # Total expense between configured range of approved
        total = approved * random.uniform(ratio_min, ratio_max)
        parts = [total / count for _ in range(count)]

        for _ in range(count):
            status = weighted_choice(["valid", "adjusted", "reversed"], [0.8, 0.15, 0.05])
            expenses.append(
                {
                    "expense_id": ids.next("E"),
                    "project_id": project_id,
                    "cost_category": item["cost_category"],
                    "amount": round(parts.pop(), 2),
                    "expense_date": rand_date(date(2026, 1, 1), date(2026, 12, 28)),
                    "payee": f"Supplier-{random.randint(1, 50)}",
                    "pay_method": weighted_choice(["bank", "card", "cash"], [0.6, 0.3, 0.1]),
                    "budget_item_id": item["budget_item_id"],
                    "status": status,
                    "change_doc_id": ids.next("CD") if status == "adjusted" else "",
                }
            )

    return expenses


def build_vouchers(expenses: List[Dict], ids: IdGen) -> List[Dict]:
    # One voucher per expense (simplified)
    vouchers = []
    for e in expenses:
        voucher_type = weighted_choice(["invoice", "approval", "bank_record"], [0.5, 0.3, 0.2])
        path = f"/voucher/{e['expense_id']}.pdf"
        vouchers.append(
            {
                "voucher_id": ids.next("V"),
                "expense_id": e["expense_id"],
                "voucher_type": voucher_type,
                "file_hash": hash_text(path),
                "file_path": path,
                "issue_date": e["expense_date"],
                "amount": e["amount"],
            }
        )

    return vouchers


def build_multimodal(expenses: List[Dict], config: Dict, ids: IdGen) -> List[Dict]:
    # Placeholder multimodal evidence for part of expenses
    evidences = []
    evid_ratio = config["multimodal"]["evidence_ratio"]

    for e in expenses:
        if random.random() < evid_ratio:
            evid_type = weighted_choice(["image", "audio"], [0.6, 0.4])
            info = "people_count=15" if evid_type == "image" else "keywords=payment, supplier"
            evidences.append(
                {
                    "evidence_id": ids.next("MM"),
                    "expense_id": e["expense_id"],
                    "evidence_type": evid_type,
                    "feature_hash": hash_text(info),
                    "extracted_info": info,
                    "confidence": round(random.uniform(0.7, 0.95), 2),
                }
            )

    return evidences


def build_audit_hash(expenses: List[Dict], evidences: List[Dict], vouchers: List[Dict], ids: IdGen) -> List[Dict]:
    # Create on-chain proof placeholders for valid expenses
    voucher_map = {v["expense_id"]: v for v in vouchers}
    evidence_map = {m["expense_id"]: m for m in evidences}

    proofs = []
    for e in expenses:
        if e["status"] != "valid":
            continue
        v = voucher_map.get(e["expense_id"])
        m = evidence_map.get(e["expense_id"])
        proofs.append(
            {
                "proof_id": ids.next("H"),
                "expense_id": e["expense_id"],
                "voucher_hash": v["file_hash"] if v else "",
                "multimodal_hash": m["feature_hash"] if m else "",
                "chain_time": e["expense_date"],
                "chain_tx_id": ids.next("TX"),
            }
        )

    return proofs


def build_execution_rate(
    project_id: str,
    budget_items: List[Dict],
    expenses: List[Dict],
    config: Dict,
    ids: IdGen,
) -> List[Dict]:
    # Compute execution rates
    stats = []
    # Per item
    for item in budget_items:
        valid_expense = sum(
            e["amount"] for e in expenses if e["cost_category"] == item["cost_category"] and e["status"] == "valid"
        )
        rate = valid_expense / item["approved_amount"] if item["approved_amount"] > 0 else 0

        normal_min, normal_max = config["execution_rate"]["normal_range"]["item"]
        warning_min, warning_max = config["execution_rate"]["warning_range"]["item"]
        status = "normal" if normal_min <= rate <= normal_max else "warning"
        anomaly = "" if status == "normal" else "check_multimodal"

        stats.append(
            {
                "stat_id": ids.next("S"),
                "project_id": project_id,
                "cost_category": item["cost_category"],
                "period_type": "project",
                "period_start": "",
                "period_end": "",
                "budget_amount": item["approved_amount"],
                "valid_expense": round(valid_expense, 2),
                "execution_rate": round(rate, 4),
                "status": status,
                "anomaly_reason": anomaly,
            }
        )

    # Overall
    total_budget = sum(i["approved_amount"] for i in budget_items)
    total_valid = sum(e["amount"] for e in expenses if e["status"] == "valid")
    overall_rate = total_valid / total_budget if total_budget > 0 else 0

    normal_min, normal_max = config["execution_rate"]["normal_range"]["overall"]
    status = "normal" if normal_min <= overall_rate <= normal_max else "warning"

    stats.append(
        {
            "stat_id": ids.next("S"),
            "project_id": project_id,
            "cost_category": "overall",
            "period_type": "project",
            "period_start": "",
            "period_end": "",
            "budget_amount": total_budget,
            "valid_expense": round(total_valid, 2),
            "execution_rate": round(overall_rate, 4),
            "status": status,
            "anomaly_reason": "" if status == "normal" else "check_multimodal",
        }
    )

    return stats


def main() -> None:
    config = load_config("configs/app_config.yaml")
    random.seed(config["output"]["random_seed"])
    ids = IdGen()

    # Phase 1: generate data
    project_count = config["project"]["project_count"]
    projects = build_projects(project_count, config, ids)
    budget_totals = build_budget_totals(projects, config, ids)

    all_budget_items = []
    all_expenses = []
    all_vouchers = []
    all_multimodal = []
    all_audit_hash = []
    all_stats = []

    for i, p in enumerate(projects, start=1):
        budget_id = budget_totals[i - 1]["budget_id"]
        items = build_budget_items(p["project_id"], budget_id, ids)
        expenses = build_expenses(items, p["project_id"], config, ids)
        vouchers = build_vouchers(expenses, ids)
        multimodal = build_multimodal(expenses, config, ids)
        proofs = build_audit_hash(expenses, multimodal, vouchers, ids)
        stats = build_execution_rate(p["project_id"], items, expenses, config, ids)

        all_budget_items.extend(items)
        all_expenses.extend(expenses)
        all_vouchers.extend(vouchers)
        all_multimodal.extend(multimodal)
        all_audit_hash.extend(proofs)
        all_stats.extend(stats)

    # Output
    data_dir = config["output"]["data_dir"]
    ensure_dir(data_dir)

    def out_path(name: str) -> str:
        return os.path.join(data_dir, name)

    save_csv(pd.DataFrame(projects), out_path("projects.csv"))
    save_csv(pd.DataFrame(budget_totals), out_path("budget_total.csv"))
    save_csv(pd.DataFrame(all_budget_items), out_path("budget_item.csv"))
    save_csv(pd.DataFrame(all_expenses), out_path("expense_detail.csv"))
    save_csv(pd.DataFrame(all_vouchers), out_path("voucher.csv"))
    save_csv(pd.DataFrame(all_multimodal), out_path("multimodal_evidence.csv"))
    save_csv(pd.DataFrame(all_audit_hash), out_path("audit_hash.csv"))
    save_csv(pd.DataFrame(all_stats), out_path("execution_rate.csv"))

    print("Phase 1 data generated. Check the /data folder.")


if __name__ == "__main__":
    main()
