"""
Phase 3 pipeline: run rule engine on sample governance questions.
Outputs a simple CSV report.
"""
from __future__ import annotations

import json

import pandas as pd

from rule_engine import run_rule_engine
from utils import ensure_dir, load_config, save_csv


def run_phase3(output_dir: str) -> None:
    config = load_config("configs/app_config.yaml")

    questions = [
        "设备采购费执行率只有30%，是否需要启动异常审计？",
        "会议费执行率160%，是否符合预算变更流程？",
        "差旅费用超标且缺少交通凭证，如何处理？",
    ]

    rows = []
    json_rows = []
    for q in questions:
        result = run_rule_engine(q, config)
        rows.append(result)
        json_rows.append(result)

    ensure_dir(output_dir)
    save_csv(pd.DataFrame(rows), f"{output_dir}/rule_engine_report.csv")
    with open(f"{output_dir}/rule_engine_report.json", "w", encoding="utf-8") as f:
        json.dump(json_rows, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    run_phase3("reports")
