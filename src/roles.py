"""
Role definitions and simple access filters.
"""
from __future__ import annotations

from typing import Dict


ROLES: Dict[str, str] = {
    "dean": "院长",
    "project_lead": "项目负责人",
    "auditor": "审计员",
}


def role_help(role: str) -> str:
    if role == "dean":
        return "全局视图，可查看所有项目汇总。"
    if role == "project_lead":
        return "仅查看本人负责的项目。"
    if role == "auditor":
        return "全局视图，重点关注异常与凭证。"
    return ""
