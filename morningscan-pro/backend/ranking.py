from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from technical import (
    band_score,
    clamp_score,
    distance_score,
    higher_is_better_score,
    lower_is_better_score,
)


@dataclass
class StrategyContract:
    option_ticker: str
    contract_type: str
    expiration_date: str
    strike: float
    delta: float
    dte: int
    open_interest: int
    volume: int
    implied_volatility: Optional[float] = None


@dataclass
class MarketSnapshot:
    ticker: str
    name: str
    price: float
    change_pct: float
    avg_dollar_vol_30d: float
    daily_rsi: Optional[float]
    weekly_rsi: Optional[float]
    hv20: Optional[float]
    relative_strength_20d: Optional[float]
    trend: Dict
    support: Optional[Dict]
    resistance: Optional[Dict]
    wick_rejection_support: bool = False
    wick_rejection_resistance: bool = False
    iv_rank: Optional[float] = None
    atm_iv: Optional[float] = None
    iv_hv_ratio: Optional[float] = None
    unusual_activity: bool = False
    put_call_ratio: Optional[float] = None
    call_put_ratio: Optional[float] = None
    call_oi_skewed_at_res: bool = False
    contracts: Dict[str, Optional[StrategyContract]] = field(default_factory=dict)


def _avg(*values: float) -> float:
    clean = [v for v in values if v is not None]
    if not clean:
        return 0.0
    return round(sum(clean) / len(clean), 1)


def _contract_score(contract: Optional[StrategyContract], oi_floor: int, delta_low: float, delta_high: float, dte_low: int, dte_high: int) -> float:
    if contract is None:
        return 0.0
    oi_score = higher_is_better_score(contract.open_interest, oi_floor, max(oi_floor, 1))
    volume_score = higher_is_better_score(contract.volume, 50, 100)
    delta_score = band_score(abs(contract.delta), delta_low, delta_high, outer_pad=max((delta_high - delta_low) * 1.5, 0.05))
    dte_score = band_score(contract.dte, dte_low, dte_high, outer_pad=max((dte_high - dte_low) / 2, 5))
    return _avg(oi_score, volume_score, delta_score, dte_score)


def _bull_trend_score(snapshot: MarketSnapshot) -> float:
    return _avg(
        100.0 if snapshot.trend.get("above_200ma") else 20.0,
        100.0 if snapshot.trend.get("above_50ma") else 30.0,
        higher_is_better_score(snapshot.relative_strength_20d, 0.0, 10.0),
    )


def _bear_trend_score(snapshot: MarketSnapshot) -> float:
    return _avg(
        100.0 if snapshot.trend.get("above_200ma") is False else 20.0,
        100.0 if snapshot.trend.get("above_50ma") is False else 30.0,
        higher_is_better_score(-(snapshot.relative_strength_20d or 0.0), 0.0, 10.0),
    )


def _long_vol_score(snapshot: MarketSnapshot, params: Dict) -> float:
    return _avg(
        lower_is_better_score(snapshot.iv_rank, float(params["long_ivr_max"]), 20.0),
        lower_is_better_score(snapshot.iv_hv_ratio, float(params["long_iv_hv_max"]), 0.5),
    )


def _short_vol_score(snapshot: MarketSnapshot, params: Dict) -> float:
    return _avg(
        higher_is_better_score(snapshot.iv_rank, float(params["short_ivr_min"]), 20.0),
        higher_is_better_score(snapshot.iv_hv_ratio, float(params["short_iv_hv_min"]), 0.4),
    )


def _bullish_flow_score(snapshot: MarketSnapshot) -> float:
    return _avg(
        100.0 if snapshot.unusual_activity else 45.0,
        higher_is_better_score(snapshot.put_call_ratio, 0.9, 0.6),
    )


def _bearish_flow_score(snapshot: MarketSnapshot) -> float:
    return _avg(
        100.0 if snapshot.unusual_activity else 45.0,
        higher_is_better_score(snapshot.call_put_ratio, 0.9, 0.6),
        100.0 if snapshot.call_oi_skewed_at_res else 45.0,
    )


def _level_view(level: Optional[Dict]) -> Optional[Dict]:
    if not level:
        return None
    return {
        "price": level.get("price"),
        "touches": level.get("touches"),
        "distance_pct": level.get("distance_pct"),
    }


def score_long_call(snapshot: MarketSnapshot, params: Dict) -> Optional[float]:
    contract = snapshot.contracts.get("long_call")
    if contract is None:
        return None

    tradability = _contract_score(
        contract,
        int(params["long_option_oi_min"]),
        float(params["long_target_delta_min"]),
        float(params["long_target_delta_max"]),
        int(params["long_dte_min"]),
        int(params["long_dte_max"]),
    )
    if tradability < 40:
        return None

    regime = _avg(
        _bull_trend_score(snapshot),
        band_score(snapshot.weekly_rsi, float(params["bullish_weekly_rsi_min"]), float(params["bullish_weekly_rsi_max"]), 15.0),
    )
    timing = _avg(
        band_score(snapshot.daily_rsi, float(params["bullish_daily_rsi_min"]), float(params["bullish_daily_rsi_max"]), 12.0),
        distance_score(snapshot.support, float(params["support_distance_max"])),
        100.0 if snapshot.wick_rejection_support else 40.0,
    )
    vol_fit = _long_vol_score(snapshot, params)
    flow = _bullish_flow_score(snapshot)
    score = tradability * 0.25 + regime * 0.25 + timing * 0.20 + vol_fit * 0.20 + flow * 0.10
    return round(score, 1)


def score_long_put(snapshot: MarketSnapshot, params: Dict) -> Optional[float]:
    contract = snapshot.contracts.get("long_put")
    if contract is None:
        return None

    tradability = _contract_score(
        contract,
        int(params["long_option_oi_min"]),
        float(params["long_target_delta_min"]),
        float(params["long_target_delta_max"]),
        int(params["long_dte_min"]),
        int(params["long_dte_max"]),
    )
    if tradability < 40:
        return None

    regime = _avg(
        _bear_trend_score(snapshot),
        band_score(snapshot.weekly_rsi, float(params["bearish_weekly_rsi_min"]), float(params["bearish_weekly_rsi_max"]), 15.0),
    )
    timing = _avg(
        band_score(snapshot.daily_rsi, float(params["bearish_daily_rsi_min"]), float(params["bearish_daily_rsi_max"]), 12.0),
        distance_score(snapshot.resistance, float(params["resistance_distance_max"])),
        100.0 if snapshot.wick_rejection_resistance else 40.0,
    )
    vol_fit = _long_vol_score(snapshot, params)
    flow = _bearish_flow_score(snapshot)
    score = tradability * 0.25 + regime * 0.25 + timing * 0.20 + vol_fit * 0.20 + flow * 0.10
    return round(score, 1)


def score_short_put(snapshot: MarketSnapshot, params: Dict) -> Optional[float]:
    contract = snapshot.contracts.get("short_put")
    if contract is None:
        return None

    tradability = _contract_score(
        contract,
        int(params["short_option_oi_min"]),
        float(params["short_target_delta_min"]),
        float(params["short_target_delta_max"]),
        int(params["short_dte_min"]),
        int(params["short_dte_max"]),
    )
    if tradability < 40:
        return None

    regime = _avg(
        _bull_trend_score(snapshot),
        band_score(snapshot.weekly_rsi, float(params["bullish_weekly_rsi_min"]), float(params["bullish_weekly_rsi_max"]), 15.0),
    )
    timing = _avg(
        band_score(snapshot.daily_rsi, float(params["bullish_daily_rsi_min"]), float(params["bullish_daily_rsi_max"]), 12.0),
        distance_score(snapshot.support, float(params["support_distance_max"])),
        100.0 if snapshot.wick_rejection_support else 40.0,
    )
    vol_fit = _short_vol_score(snapshot, params)
    flow = _bullish_flow_score(snapshot)
    score = tradability * 0.25 + regime * 0.20 + timing * 0.20 + vol_fit * 0.25 + flow * 0.10
    return round(score, 1)


def score_short_call(snapshot: MarketSnapshot, params: Dict) -> Optional[float]:
    contract = snapshot.contracts.get("short_call")
    if contract is None:
        return None

    tradability = _contract_score(
        contract,
        int(params["short_option_oi_min"]),
        float(params["short_target_delta_min"]),
        float(params["short_target_delta_max"]),
        int(params["short_dte_min"]),
        int(params["short_dte_max"]),
    )
    if tradability < 40:
        return None

    regime = _avg(
        _bear_trend_score(snapshot),
        band_score(snapshot.weekly_rsi, float(params["bearish_weekly_rsi_min"]), float(params["bearish_weekly_rsi_max"]), 15.0),
    )
    timing = _avg(
        band_score(snapshot.daily_rsi, float(params["bearish_daily_rsi_min"]), float(params["bearish_daily_rsi_max"]), 12.0),
        distance_score(snapshot.resistance, float(params["resistance_distance_max"])),
        100.0 if snapshot.wick_rejection_resistance else 40.0,
    )
    vol_fit = _short_vol_score(snapshot, params)
    flow = _bearish_flow_score(snapshot)
    score = tradability * 0.25 + regime * 0.20 + timing * 0.20 + vol_fit * 0.25 + flow * 0.10
    return round(score, 1)


def _build_rows(snapshots: List[MarketSnapshot], score_fn, contract_key: str, params: Dict) -> List[Dict]:
    rows = []
    for snapshot in snapshots:
        score = score_fn(snapshot, params)
        if score is None:
            continue
        contract = snapshot.contracts.get(contract_key)
        rows.append({
            "ticker": snapshot.ticker,
            "name": snapshot.name,
            "price": snapshot.price,
            "change_pct": snapshot.change_pct,
            "daily_rsi": snapshot.daily_rsi,
            "weekly_rsi": snapshot.weekly_rsi,
            "iv_rank": snapshot.iv_rank,
            "atm_iv": snapshot.atm_iv,
            "hv20": snapshot.hv20,
            "iv_hv_ratio": snapshot.iv_hv_ratio,
            "relative_strength_20d": snapshot.relative_strength_20d,
            "support": _level_view(snapshot.support),
            "resistance": _level_view(snapshot.resistance),
            "unusual_activity": snapshot.unusual_activity,
            "call_oi_skewed_at_res": snapshot.call_oi_skewed_at_res,
            "contract": {
                "ticker": contract.option_ticker,
                "expiration_date": contract.expiration_date,
                "dte": contract.dte,
                "delta": round(contract.delta, 2),
                "strike": contract.strike,
                "open_interest": contract.open_interest,
                "volume": contract.volume,
            } if contract else None,
            "score": score,
        })
    rows.sort(key=lambda item: item["score"], reverse=True)
    top_n = int(params["top_n_per_strategy"])
    for idx, row in enumerate(rows[:top_n], start=1):
        row["rank"] = idx
    return rows[:top_n]


def _count_available(snapshots: List[MarketSnapshot], key: str) -> int:
    return sum(1 for snapshot in snapshots if snapshot.contracts.get(key) is not None)


def build_strategy_diagnostics(snapshots: List[MarketSnapshot], params: Dict) -> Dict:
    long_calls = _build_rows(snapshots, score_long_call, "long_call", params)
    short_calls = _build_rows(snapshots, score_short_call, "short_call", params)
    long_puts = _build_rows(snapshots, score_long_put, "long_put", params)
    short_puts = _build_rows(snapshots, score_short_put, "short_put", params)

    diagnostics = {
        "long_calls": {
            "contract_available": _count_available(snapshots, "long_call"),
            "top_score": long_calls[0]["score"] if long_calls else None,
            "candidates_ranked": len(long_calls),
        },
        "short_calls": {
            "contract_available": _count_available(snapshots, "short_call"),
            "top_score": short_calls[0]["score"] if short_calls else None,
            "candidates_ranked": len(short_calls),
        },
        "long_puts": {
            "contract_available": _count_available(snapshots, "long_put"),
            "top_score": long_puts[0]["score"] if long_puts else None,
            "candidates_ranked": len(long_puts),
        },
        "short_puts": {
            "contract_available": _count_available(snapshots, "short_put"),
            "top_score": short_puts[0]["score"] if short_puts else None,
            "candidates_ranked": len(short_puts),
        },
    }

    return {
        "long_calls": long_calls,
        "short_calls": short_calls,
        "long_puts": long_puts,
        "short_puts": short_puts,
        "strategy_diagnostics": diagnostics,
    }
