"""Utility helpers for Phase 1."""
from __future__ import annotations

import hashlib
import os
import random
from datetime import date, timedelta
from typing import Any, Dict, List

import pandas as pd
import yaml


def load_config(path: str) -> Dict[str, Any]:
    # Load YAML config file
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def read_csv_robust(path: str) -> pd.DataFrame:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return pd.read_csv(path, encoding=enc)
        except pd.errors.EmptyDataError:
            return pd.DataFrame()
        except UnicodeDecodeError:
            continue
        except Exception:
            break
    try:
        return pd.read_csv(path, encoding="utf-8", encoding_errors="ignore")
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def save_csv(df: pd.DataFrame, path: str) -> None:
    df.to_csv(path, index=False, encoding="utf-8-sig")


def make_id(prefix: str, index: int) -> str:
    # Create a stable ID with prefix
    return f"{prefix}{index:04d}"


def hash_text(text: str) -> str:
    # Simple SHA256 hash (used for voucher/multimodal placeholders)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ensure_dir(path: str) -> None:
    # Create directory if missing
    os.makedirs(path, exist_ok=True)


def rand_date(start: date, end: date) -> date:
    # Random date between start and end (inclusive)
    delta = (end - start).days
    return start + timedelta(days=random.randint(0, max(delta, 1)))


def weighted_choice(options: List[str], weights: List[float]) -> str:
    # Random choice with weights
    return random.choices(options, weights=weights, k=1)[0]
