from __future__ import annotations

import json
from pathlib import Path
from typing import Dict


DEFAULT_PARAMS: Dict[str, float | int | bool] = {
    "top_n_per_strategy": 10,
    "universe_min_market_cap_b": 3.0,
    "universe_min_dollar_vol_m": 75.0,
    "universe_min_iv_pct": 20.0,
    "universe_min_price": 15.0,
    "universe_size": 800,
    "long_dte_min": 45,
    "long_dte_max": 90,
    "short_dte_min": 30,
    "short_dte_max": 50,
    "long_target_delta_min": 0.55,
    "long_target_delta_max": 0.70,
    "short_target_delta_min": 0.15,
    "short_target_delta_max": 0.30,
    "long_option_oi_min": 500,
    "short_option_oi_min": 1000,
    "support_distance_max": 4.0,
    "resistance_distance_max": 4.0,
    "sr_min_touches": 1,
    "sr_lookback_days": 180,
    "bullish_daily_rsi_min": 38.0,
    "bullish_daily_rsi_max": 52.0,
    "bullish_weekly_rsi_min": 45.0,
    "bullish_weekly_rsi_max": 70.0,
    "bearish_daily_rsi_min": 48.0,
    "bearish_daily_rsi_max": 62.0,
    "bearish_weekly_rsi_min": 30.0,
    "bearish_weekly_rsi_max": 55.0,
    "long_ivr_max": 35.0,
    "short_ivr_min": 50.0,
    "long_iv_hv_max": 1.10,
    "short_iv_hv_min": 1.20,
    "adaptive_fill": True,
}


SAVE_PATH = Path(__file__).resolve().with_name("saved_defaults.json")


def _normalize(params: Dict) -> Dict:
    merged = {**DEFAULT_PARAMS, **(params or {})}
    out: Dict = {}
    for key, default_value in DEFAULT_PARAMS.items():
        value = merged.get(key, default_value)
        if isinstance(default_value, bool):
            out[key] = bool(value)
        elif isinstance(default_value, int):
            out[key] = int(float(value))
        else:
            out[key] = float(value)
    return out


def load_defaults() -> Dict:
    if not SAVE_PATH.exists():
        return dict(DEFAULT_PARAMS)
    try:
        data = json.loads(SAVE_PATH.read_text())
    except Exception:
        return dict(DEFAULT_PARAMS)
    return _normalize(data)


def save_defaults(params: Dict) -> Dict:
    normalized = _normalize(params)
    SAVE_PATH.write_text(json.dumps(normalized, indent=2))
    return normalized


def universe_params(params: Dict) -> Dict:
    keys = [
        "universe_min_market_cap_b",
        "universe_min_dollar_vol_m",
        "universe_min_iv_pct",
        "universe_min_price",
        "universe_size",
        "long_dte_min",
        "short_dte_min",
        "short_dte_max",
    ]
    return {key: params[key] for key in keys if key in params}
