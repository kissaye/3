"""
Phase 2: Lightweight multimodal processing (stub).
This module does NOT call any external API. It only attaches placeholder
attributes to expenses based on existing `multimodal_evidence.csv`.
"""
from __future__ import annotations

from typing import Dict

import pandas as pd


def summarize_multimodal(evidence_df: pd.DataFrame) -> Dict[str, Dict]:
    # Summarize multimodal evidence per expense_id
    summary = {}
    if evidence_df.empty:
        return summary

    for expense_id, group in evidence_df.groupby("expense_id"):
        # Simple aggregation
        types = group["evidence_type"].tolist()
        info = "; ".join(group["extracted_info"].astype(str).tolist())
        avg_conf = round(group["confidence"].mean(), 2)

        summary[expense_id] = {
            "evidence_count": len(group),
            "evidence_types": ",".join(sorted(set(types))),
            "evidence_info": info,
            "avg_confidence": avg_conf,
        }

    return summary
