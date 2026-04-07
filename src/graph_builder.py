"""
Phase 2: Build an interactive project graph with PyVis.
Input: CSV files from Phase 1.
Output: reports/project_graph.html
"""
from __future__ import annotations

from typing import Dict

import networkx as nx
import pandas as pd
from pyvis.network import Network

from multimodal_stub import summarize_multimodal


NODE_STYLE = {
    "project": {"color": "#2F6690", "shape": "box"},
    "budget": {"color": "#3A7CA5", "shape": "ellipse"},
    "budget_item": {"color": "#81C3D7", "shape": "dot"},
    "expense": {"color": "#F2C14E", "shape": "dot"},
}


def build_graph(
    projects: pd.DataFrame,
    budget_total: pd.DataFrame,
    budget_item: pd.DataFrame,
    expense_detail: pd.DataFrame,
    evidence_df: pd.DataFrame,
) -> nx.DiGraph:
    # Build a directed graph
    g = nx.DiGraph()

    # Multimodal summary (expense_id -> summary dict)
    mm_summary = summarize_multimodal(evidence_df)

    # Project nodes
    for _, row in projects.iterrows():
        node_id = row["project_id"]
        g.add_node(
            node_id,
            label=row["project_name"],
            node_type="project",
            project_type=row["project_type"],
            risk_level=row["risk_level"],
            status=row["status"],
        )

    # Budget total nodes (one per project)
    for _, row in budget_total.iterrows():
        node_id = row["budget_id"]
        g.add_node(
            node_id,
            label=f"Budget {row['budget_id']}",
            node_type="budget",
            approved_budget_total=row["approved_budget_total"],
        )
        g.add_edge(row["project_id"], node_id, label="has_budget")

    # Budget item nodes
    for _, row in budget_item.iterrows():
        node_id = row["budget_item_id"]
        g.add_node(
            node_id,
            label=row["cost_category"],
            node_type="budget_item",
            approved_amount=row["approved_amount"],
        )
        g.add_edge(row["budget_id"], node_id, label="includes")

    # Expense nodes
    for _, row in expense_detail.iterrows():
        node_id = row["expense_id"]
        mm = mm_summary.get(node_id, {})
        g.add_node(
            node_id,
            label=f"Expense {row['expense_id']}",
            node_type="expense",
            amount=row["amount"],
            status=row["status"],
            evidence_count=mm.get("evidence_count", 0),
            evidence_types=mm.get("evidence_types", ""),
        )
        g.add_edge(row["budget_item_id"], node_id, label="spent")

    return g


def export_pyvis(g: nx.DiGraph, output_html: str) -> None:
    # Export the graph as interactive HTML
    # Use write_html with notebook=False to avoid template issues in some environments.
    net = Network(height="700px", width="100%", bgcolor="#F8F9FA", directed=True)
    net.barnes_hut()

    for node_id, data in g.nodes(data=True):
        n_type = data.get("node_type")
        style = NODE_STYLE.get(n_type, {})
        title_lines = [f"{k}: {v}" for k, v in data.items() if k != "label"]
        title = "<br>".join(title_lines)
        net.add_node(
            node_id,
            label=data.get("label", node_id),
            title=title,
            color=style.get("color"),
            shape=style.get("shape"),
        )

    for u, v, edata in g.edges(data=True):
        net.add_edge(u, v, label=edata.get("label", ""))

    # Avoid net.show() which may assume notebook templates
    net.write_html(output_html, notebook=False, open_browser=False)


if __name__ == "__main__":
    # Manual test hook (not used in main pipeline)
    pass
