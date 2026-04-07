"""
AI analysis layer: budget forecasting, anomaly detection, performance evaluation, resource optimization.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Dict

import numpy as np
import pandas as pd

from llm_client import LLMClient


def _safe_float(val: object, default: float = 0.0) -> float:
    try:
        return float(val)
    except Exception:
        return default


def _monthly_spend(expense_detail: pd.DataFrame) -> pd.DataFrame:
    if expense_detail.empty:
        return pd.DataFrame(columns=["project_id", "period", "amount"])
    df = expense_detail.copy()
    df["expense_date"] = pd.to_datetime(df["expense_date"], errors="coerce")
    df = df.dropna(subset=["expense_date"])
    if df.empty:
        return pd.DataFrame(columns=["project_id", "period", "amount"])
    df["period"] = df["expense_date"].dt.to_period("M")
    return df.groupby(["project_id", "period"])["amount"].sum().reset_index()


def _forecast_budget_for_project(
    monthly_df: pd.DataFrame,
    project_id: str,
    budget_total_val: float,
    growth: float,
) -> float:
    series = monthly_df[monthly_df["project_id"] == project_id].sort_values("period")["amount"].values
    if series.size == 0:
        return round(budget_total_val * (1 + growth), 2)
    if series.size == 1:
        annual_pred = float(series[0]) * 12
    else:
        x = np.arange(series.size)
        slope, intercept = np.polyfit(x, series, 1)
        next_month = max(0.0, intercept + slope * series.size)
        annual_pred = max(next_month, float(np.mean(series))) * 12
    if budget_total_val > 0:
        annual_pred = min(max(annual_pred, budget_total_val * 0.5), budget_total_val * 1.5)
    return round(float(annual_pred), 2)


def _robust_zscore(value: float, ref: np.ndarray) -> float:
    if ref.size == 0:
        return 0.0
    median = float(np.median(ref))
    mad = float(np.median(np.abs(ref - median)))
    if mad < 1e-6:
        return 0.0
    return abs(value - median) / (1.4826 * mad)


def _missing_ratio(target_ids: set, ref_df: pd.DataFrame, ref_col: str) -> float:
    if not target_ids:
        return 0.0
    if ref_df.empty or ref_col not in ref_df.columns:
        return 1.0
    present = set(ref_df[ref_col].dropna().unique().tolist())
    missing = target_ids - present
    return len(missing) / max(len(target_ids), 1)


def _analysis_ai_config(config: Dict) -> Dict:
    cfg = config.get("analysis_ai") or config.get("risk_ai") or {}
    if not cfg.get("enabled", False):
        return {}
    return cfg


def _ai_summary(
    project_name: str,
    project_type: str,
    budget_total_val: float,
    exec_rate: float,
    anomaly_score: float,
    performance_score: float,
    miss_voucher: float,
    miss_mm: float,
    latest_spend_val: float,
    suggestion: str,
    config: Dict,
) -> str:
    cfg = _analysis_ai_config(config)
    if not cfg:
        return ""
    client = LLMClient(
        provider=cfg.get("ai_provider", ""),
        api_key_env=cfg.get("api_key_env", "OPENAI_API_KEY"),
        endpoint=cfg.get("endpoint", ""),
        model=cfg.get("model", ""),
        dry_run=cfg.get("dry_run", True),
    )
    prompt = (
        "请作为高校治理审计助手，根据以下项目指标输出一段中文分析（80-120字，非Markdown）。"
        "内容包含：风险判断、关键异常点、改进建议。请保持客观、可执行。\n"
        f"项目名称：{project_name}\n"
        f"项目类型：{project_type}\n"
        f"预算总额：{budget_total_val:.2f}\n"
        f"执行率：{exec_rate * 100:.1f}%\n"
        f"异常评分：{anomaly_score:.1f}\n"
        f"绩效评分：{performance_score:.1f}\n"
        f"缺失凭证比例：{miss_voucher * 100:.1f}%\n"
        f"缺失多模态比例：{miss_mm * 100:.1f}%\n"
        f"最近月支出：{latest_spend_val:.2f}\n"
        f"规则建议：{suggestion}\n"
    )
    resp = client.generate(prompt)
    content = (resp.get("content") or "").strip()
    return content


def build_analysis_report(
    projects: pd.DataFrame,
    budget_total: pd.DataFrame,
    execution_rate: pd.DataFrame,
    expense_detail: pd.DataFrame,
    voucher: pd.DataFrame,
    multimodal: pd.DataFrame,
    config: Dict,
) -> pd.DataFrame:
    if projects.empty:
        return pd.DataFrame(
            columns=[
                "analysis_id",
                "project_id",
                "forecast_budget",
                "anomaly_score",
                "performance_score",
                "suggestion",
                "kpi_breakdown",
                "anomaly_detail",
                "created_at",
            ]
        )

    overall = execution_rate[execution_rate["cost_category"] == "overall"] if not execution_rate.empty else pd.DataFrame()
    rate_map = {row["project_id"]: _safe_float(row["execution_rate"]) for _, row in overall.iterrows()} if not overall.empty else {}

    monthly = _monthly_spend(expense_detail)
    latest_month = monthly.groupby("project_id")["period"].max().reset_index()
    latest_spend = monthly.merge(latest_month, on=["project_id", "period"], how="inner")
    latest_map = {row["project_id"]: _safe_float(row["amount"]) for _, row in latest_spend.iterrows()}

    type_map = {row["project_id"]: row.get("project_type", "other") for _, row in projects.iterrows()}
    growth_cfg = config.get("analysis", {}).get("budget_growth", {})
    default_growth = float(config.get("analysis", {}).get("default_budget_growth", 0.05))

    weights = config.get("analysis", {}).get("anomaly_weights", {})
    w_exec = float(weights.get("execution_rate", 0.35))
    w_voucher = float(weights.get("voucher_missing", 0.25))
    w_mm = float(weights.get("multimodal_missing", 0.2))
    w_spend = float(weights.get("spend_spike", 0.2))

    kpi_weights = config.get("analysis", {}).get("kpi_weights", {})
    w_econ = float(kpi_weights.get("economic", 0.35))
    w_eff = float(kpi_weights.get("efficiency", 0.25))
    w_effec = float(kpi_weights.get("effectiveness", 0.25))
    w_strat = float(kpi_weights.get("strategic", 0.15))

    strategic_cfg = config.get("analysis", {}).get("strategic_priority", {})

    thresholds = config.get("analysis", {}).get("thresholds", {})
    anomaly_high = float(thresholds.get("anomaly_high", 70))
    perf_low = float(thresholds.get("performance_low", 60))
    perf_high = float(thresholds.get("performance_high", 85))

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rows = []
    for idx, row in projects.iterrows():
        pid = row["project_id"]
        ptype = row.get("project_type", "other")
        budget_total_val = float(budget_total[budget_total["project_id"] == pid]["approved_budget_total"].sum()) if not budget_total.empty else 0.0
        exec_rate = rate_map.get(pid, 0.0)

        growth = float(growth_cfg.get(ptype, default_growth))
        forecast_budget = _forecast_budget_for_project(monthly, pid, budget_total_val, growth)

        exp_df = expense_detail[expense_detail["project_id"] == pid] if not expense_detail.empty else pd.DataFrame()
        expense_ids = set(exp_df["expense_id"].tolist()) if not exp_df.empty else set()

        miss_voucher = _missing_ratio(expense_ids, voucher, "expense_id")
        miss_mm = _missing_ratio(expense_ids, multimodal, "expense_id")

        latest_spend_val = latest_map.get(pid, 0.0)
        ref_spend = np.array(
            [
                _safe_float(v)
                for k, v in latest_map.items()
                if type_map.get(k, "other") == ptype and k != pid
            ],
            dtype=float,
        )
        spend_z = _robust_zscore(latest_spend_val, ref_spend)
        spend_component = min(spend_z / 3.0, 1.0)

        exec_component = min(abs(exec_rate - 1.0) / 0.5, 1.0)
        anomaly_score = (w_exec * exec_component + w_voucher * miss_voucher + w_mm * miss_mm + w_spend * spend_component)
        anomaly_score = round(float(anomaly_score / max(w_exec + w_voucher + w_mm + w_spend, 1e-6) * 100), 2)

        # Performance KPI
        economic = max(0.0, 100.0 - min(abs(exec_rate - 1.0) * 100.0, 100.0))
        if exp_df.empty:
            efficiency = 100.0
            validity_ratio = 1.0
        else:
            total_amount = float(exp_df["amount"].sum())
            valid_amount = float(exp_df.loc[exp_df["status"] == "valid", "amount"].sum())
            validity_ratio = valid_amount / total_amount if total_amount > 0 else 1.0
            efficiency = max(0.0, 100.0 * validity_ratio)

        effectiveness = max(0.0, 100.0 * (1 - 0.5 * miss_voucher - 0.5 * miss_mm))
        strategic = float(strategic_cfg.get(ptype, 0.7)) * 100.0

        perf = (w_econ * economic + w_eff * efficiency + w_effec * effectiveness + w_strat * strategic) / max(
            w_econ + w_eff + w_effec + w_strat, 1e-6
        )
        performance_score = round(float(perf), 2)

        if anomaly_score >= anomaly_high:
            suggestion = "异常显著，建议启动专项审计并核验证据链。"
        elif performance_score < perf_low:
            suggestion = "绩效偏低，建议优化执行流程并加强预算控制。"
        elif performance_score >= perf_high and anomaly_score < 40:
            suggestion = "绩效良好且风险低，可考虑适度增加资源。"
        else:
            suggestion = "运行平稳，保持监测与常规复核。"

        ai_summary = _ai_summary(
            project_name=str(row.get("project_name", "")),
            project_type=str(ptype),
            budget_total_val=budget_total_val,
            exec_rate=exec_rate,
            anomaly_score=anomaly_score,
            performance_score=performance_score,
            miss_voucher=miss_voucher,
            miss_mm=miss_mm,
            latest_spend_val=latest_spend_val,
            suggestion=suggestion,
            config=config,
        )
        if ai_summary and not ai_summary.startswith("[ERROR]") and not ai_summary.startswith("[DRY_RUN]"):
            suggestion = ai_summary

        kpi_breakdown_cn = {
            "经济维度评分": round(economic, 2),
            "效率维度评分": round(efficiency, 2),
            "效益维度评分": round(effectiveness, 2),
            "战略契合度评分": round(strategic, 2),
            "有效支出占比": round(validity_ratio, 3),
            "缺失凭证比例": round(miss_voucher, 3),
            "缺失多模态比例": round(miss_mm, 3),
        }
        if ai_summary:
            kpi_breakdown_cn["AI分析结论"] = ai_summary

        anomaly_detail_cn = {
            "执行率偏离": round(abs(exec_rate - 1.0), 3),
            "缺失凭证比例": round(miss_voucher, 3),
            "缺失多模态比例": round(miss_mm, 3),
            "最近月份支出": round(latest_spend_val, 2),
            "支出异常Z值": round(spend_z, 3),
        }

        rows.append(
            {
                "analysis_id": f"AN{datetime.now().strftime('%Y%m%d%H%M%S%f')}{idx:03d}",
                "project_id": pid,
                "forecast_budget": forecast_budget,
                "anomaly_score": anomaly_score,
                "performance_score": performance_score,
                "suggestion": suggestion,
                "ai_summary": ai_summary,
                "kpi_breakdown": json.dumps(kpi_breakdown_cn, ensure_ascii=False),
                "anomaly_detail": json.dumps(anomaly_detail_cn, ensure_ascii=False),
                "created_at": now_str,
            }
        )

    return pd.DataFrame(rows)


def build_optimization_plan(
    projects: pd.DataFrame,
    budget_total: pd.DataFrame,
    analysis_report: pd.DataFrame,
    config: Dict,
) -> pd.DataFrame:
    if projects.empty or budget_total.empty or analysis_report.empty:
        return pd.DataFrame(
            columns=[
                "opt_id",
                "project_id",
                "current_budget",
                "suggested_budget",
                "delta_budget",
                "action",
                "reason",
                "created_at",
            ]
        )

    opt_cfg = config.get("analysis", {}).get("optimization", {})
    max_adjust_ratio = float(opt_cfg.get("max_adjust_ratio", 0.1))
    risk_penalty = float(opt_cfg.get("high_risk_penalty", 0.5))
    weights = opt_cfg.get("priority_weights", {})
    w_perf = float(weights.get("performance", 0.6))
    w_anom = float(weights.get("anomaly", 0.3))
    w_strat = float(weights.get("strategic", 0.1))
    strategic_cfg = config.get("analysis", {}).get("strategic_priority", {})

    total_budget = float(budget_total["approved_budget_total"].sum())
    if total_budget <= 0:
        return pd.DataFrame()

    perf_map = {row["project_id"]: _safe_float(row["performance_score"]) for _, row in analysis_report.iterrows()}
    anom_map = {row["project_id"]: _safe_float(row["anomaly_score"]) for _, row in analysis_report.iterrows()}

    priorities = {}
    for _, row in projects.iterrows():
        pid = row["project_id"]
        ptype = row.get("project_type", "other")
        perf = perf_map.get(pid, 50.0) / 100.0
        anom = anom_map.get(pid, 0.0) / 100.0
        strategic = float(strategic_cfg.get(ptype, 0.7))
        priorities[pid] = w_perf * perf - w_anom * anom + w_strat * strategic

    mean_score = float(np.mean(list(priorities.values()))) if priorities else 0.0
    centered = {k: v - mean_score for k, v in priorities.items()}
    denom = sum(abs(v) for v in centered.values())
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    rows = []
    for idx, row in projects.iterrows():
        pid = row["project_id"]
        risk_level = row.get("risk_level", "")
        cur_budget = float(budget_total[budget_total["project_id"] == pid]["approved_budget_total"].sum())
        if denom > 1e-6:
            delta = total_budget * max_adjust_ratio * (centered.get(pid, 0.0) / denom)
        else:
            delta = 0.0

        if risk_level == "high" and delta > 0:
            delta *= risk_penalty

        suggested = max(0.0, cur_budget + delta)
        action = "increase" if delta > 1 else ("decrease" if delta < -1 else "keep")

        reason = f"绩效{perf_map.get(pid, 50.0):.1f}, 风险{anom_map.get(pid, 0.0):.1f}"

        rows.append(
            {
                "opt_id": f"OP{datetime.now().strftime('%Y%m%d%H%M%S%f')}{idx:03d}",
                "project_id": pid,
                "current_budget": round(cur_budget, 2),
                "suggested_budget": round(suggested, 2),
                "delta_budget": round(delta, 2),
                "action": action,
                "reason": reason,
                "created_at": now_str,
            }
        )

    return pd.DataFrame(rows)
