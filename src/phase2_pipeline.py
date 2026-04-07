"""
Phase 2 pipeline: read CSVs, build graph, export HTML.
"""
from __future__ import annotations

import os

import pandas as pd

from graph_builder import build_graph, export_pyvis
from utils import ensure_dir, read_csv_robust


def _load_csv(path: str, columns: list | None = None) -> pd.DataFrame:
    if not os.path.exists(path):
        return pd.DataFrame(columns=columns or [])
    df = read_csv_robust(path)
    return df if not df.empty else pd.DataFrame(columns=columns or [])


def run_phase2(data_dir: str, output_html: str) -> None:
    # Load Phase 1 outputs (graceful when optional files missing)
    projects = _load_csv(f"{data_dir}/projects.csv")
    budget_total = _load_csv(f"{data_dir}/budget_total.csv")
    budget_item = _load_csv(f"{data_dir}/budget_item.csv")
    expense_detail = _load_csv(f"{data_dir}/expense_detail.csv")
    evidence_df = _load_csv(
        f"{data_dir}/multimodal_evidence.csv",
        columns=["expense_id", "evidence_type", "extracted_info", "confidence"],
    )

    g = build_graph(projects, budget_total, budget_item, expense_detail, evidence_df)
    export_pyvis(g, output_html)


if __name__ == "__main__":
    ensure_dir("reports")
    run_phase2("data", "reports/project_graph.html")
