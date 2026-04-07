"""
Data schemas for Phase 1.
Use dataclasses to keep things simple and readable.
"""
from dataclasses import dataclass
from datetime import date
from typing import Optional


@dataclass
class ProjectBase:
    # Basic project info
    project_id: str
    project_name: str
    project_type: str  # research / teaching / innovation / other
    dept_id: str
    leader_id: str
    start_date: date
    end_date: date
    risk_level: str  # low / medium / high
    status: str  # ongoing / completed / paused


@dataclass
class BudgetTotal:
    # Project-level budget summary
    budget_id: str
    project_id: str
    base_budget_total: float
    adjustment_ratio: float
    adjust_budget: float
    approved_budget_total: float
    approval_date: date
    adjust_reason: Optional[str]
    adjust_date: Optional[date]


@dataclass
class BudgetItem:
    # Budget category breakdown
    budget_item_id: str
    budget_id: str
    cost_category: str  # personnel / equipment / travel / meeting / office
    base_amount: float
    approved_amount: float
    calc_formula: str
    data_source: str


@dataclass
class ExpenseDetail:
    # Expense detail record
    expense_id: str
    project_id: str
    cost_category: str
    amount: float
    expense_date: date
    payee: str
    pay_method: str
    budget_item_id: str
    status: str  # valid / adjusted / reversed
    change_doc_id: Optional[str]


@dataclass
class Voucher:
    # Supporting voucher info
    voucher_id: str
    expense_id: str
    voucher_type: str
    file_hash: str
    file_path: str
    issue_date: date
    amount: float


@dataclass
class MultimodalEvidence:
    # Multimodal evidence placeholder (future integration)
    evidence_id: str
    expense_id: str
    evidence_type: str  # image / audio
    feature_hash: str
    extracted_info: str
    confidence: float


@dataclass
class AuditHash:
    # On-chain proof placeholder
    proof_id: str
    expense_id: str
    voucher_hash: str
    multimodal_hash: str
    chain_time: date
    chain_tx_id: str


@dataclass
class ExecutionRate:
    # Execution rate statistics
    stat_id: str
    project_id: str
    cost_category: str  # overall or item category
    period_type: str  # monthly / quarterly / yearly / project
    period_start: date
    period_end: date
    budget_amount: float
    valid_expense: float
    execution_rate: float
    status: str  # normal / warning
    anomaly_reason: Optional[str]
