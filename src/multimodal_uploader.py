"""
Save uploaded files and append multimodal evidence to CSV.
This module is shared by batch pipeline and API-based upload flows.
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Dict, List

import pandas as pd

from multimodal_processor import enrich_with_ai, extract_evidence
from utils import ensure_dir, hash_text, read_csv_robust, save_csv


EVIDENCE_COLUMNS = [
    "evidence_id",
    "expense_id",
    "evidence_type",
    "feature_hash",
    "extracted_info",
    "confidence",
    "ai_summary",
]


def _load_or_init_evidence(path: str) -> pd.DataFrame:
    if not os.path.exists(path):
        return pd.DataFrame(columns=EVIDENCE_COLUMNS)
    df = read_csv_robust(path)
    if df.empty:
        return pd.DataFrame(columns=EVIDENCE_COLUMNS)
    return df


def append_evidence(
    expense_id: str,
    file_paths: List[str],
    evidence_csv: str,
) -> int:
    # Append extracted evidence rows to CSV
    df = _load_or_init_evidence(evidence_csv)
    rows = []

    for fpath in file_paths:
        meta = extract_evidence(fpath)
        ai_summary = enrich_with_ai(fpath, meta["extracted_info"])
        feature_hash = hash_text(fpath + meta["extracted_info"])
        evidence_id = "MM" + datetime.now().strftime("%Y%m%d%H%M%S%f")
        rows.append(
            {
                "evidence_id": evidence_id,
                "expense_id": expense_id,
                "evidence_type": meta["evidence_type"],
                "feature_hash": feature_hash,
                "extracted_info": meta["extracted_info"],
                "confidence": meta["confidence"],
                "ai_summary": ai_summary,
            }
        )

    if rows:
        df = pd.concat([df, pd.DataFrame(rows)], ignore_index=True)
        save_csv(df, evidence_csv)

    return len(rows)


def save_uploads(base_dir: str, expense_id: str, files: List[Dict]) -> List[str]:
    # Save uploaded files under a folder per expense_id
    out_dir = os.path.join(base_dir, expense_id)
    ensure_dir(out_dir)

    saved_paths = []
    for f in files:
        out_path = os.path.join(out_dir, f["name"])
        with open(out_path, "wb") as w:
            w.write(f["data"])
        saved_paths.append(out_path)

    return saved_paths
