from __future__ import annotations

import asyncio
import inspect
import logging
import os
from datetime import datetime
from typing import Dict, List, Optional

import aiohttp

from defaults_store import DEFAULT_PARAMS
from polygon_client import get_daily_bars, get_options_chain, get_ticker_name
from ranking import MarketSnapshot, StrategyContract, build_strategy_diagnostics
from technical import (
    aggregate_weekly_bars_from_daily,
    calculate_historical_volatility,
    calculate_return_pct,
    calculate_rsi,
    get_nearest_resistance,
    get_nearest_support,
    get_trend,
    has_wick_rejection,
    detect_unusual_activity,
    call_oi_skewed_at_resistance,
    relative_strength_vs_benchmark,
)
from universe import get_universe


logger = logging.getLogger(__name__)

BATCH_SIZE = 8
BATCH_DELAY = 1.2


def _days_to_expiry(expiration_date: str) -> Optional[int]:
    try:
        exp = datetime.strptime(expiration_date[:10], "%Y-%m-%d").date()
    except Exception:
        return None
    return (exp - datetime.utcnow().date()).days


def _compute_iv_metrics(chain: List[Dict], current_price: float) -> Dict[str, Optional[float]]:
    all_ivs: List[float] = []
    atm_ivs: List[float] = []

    for opt in chain:
        details = opt.get("details") or {}
        strike = details.get("strike_price")
        iv = opt.get("implied_volatility")
        if not iv or iv <= 0 or not strike or not current_price:
            continue
        all_ivs.append(float(iv))
        if abs(float(strike) - current_price) / current_price < 0.03:
            atm_ivs.append(float(iv))

    if not all_ivs or not atm_ivs:
        return {"iv_rank": None, "atm_iv_pct": None}

    current_iv = sum(atm_ivs) / len(atm_ivs)
    iv_min = min(all_ivs)
    iv_max = max(all_ivs)
    if iv_max <= iv_min:
        iv_rank = 50.0
    else:
        iv_rank = (current_iv - iv_min) / (iv_max - iv_min) * 100

    return {
        "iv_rank": round(min(max(iv_rank, 0.0), 100.0), 1),
        "atm_iv_pct": round(current_iv * 100, 2),
    }


def _select_contract(
    chain: List[Dict],
    contract_type: str,
    dte_min: int,
    dte_max: int,
    delta_min: float,
    delta_max: float,
) -> Optional[StrategyContract]:
    target_delta = (delta_min + delta_max) / 2
    best = None
    best_score = None

    for opt in chain:
        details = opt.get("details") or {}
        if details.get("contract_type") != contract_type:
            continue

        expiration_date = details.get("expiration_date")
        if not expiration_date:
            continue
        dte = _days_to_expiry(expiration_date)
        if dte is None or dte < dte_min or dte > dte_max:
            continue

        greeks = opt.get("greeks") or {}
        delta = greeks.get("delta")
        if delta is None:
            continue

        abs_delta = abs(float(delta))
        delta_distance = abs(abs_delta - target_delta)
        oi = int(opt.get("open_interest", 0) or 0)
        volume = int(((opt.get("day") or {}).get("volume", 0)) or 0)
        iv = opt.get("implied_volatility")
        strike = float(details.get("strike_price", 0) or 0)

        score = (
            (1 - min(delta_distance / max(target_delta, 0.05), 2)) * 100
            + min(oi / 25, 120)
            + min(volume / 2, 60)
        )

        if best_score is None or score > best_score:
            best_score = score
            best = StrategyContract(
                option_ticker=details.get("ticker", ""),
                contract_type=contract_type,
                expiration_date=expiration_date,
                strike=strike,
                delta=float(delta),
                dte=dte,
                open_interest=oi,
                volume=volume,
                implied_volatility=round(float(iv) * 100, 2) if iv else None,
            )

    return best


async def process_ticker(
    session: aiohttp.ClientSession,
    ticker: str,
    params: Dict,
    benchmark_bars: List[Dict],
) -> Optional[MarketSnapshot]:
    try:
        daily_bars, name = await asyncio.gather(
            get_daily_bars(session, ticker, days=365),
            get_ticker_name(session, ticker),
        )
        if not daily_bars or len(daily_bars) < 220:
            return None

        weekly_bars = aggregate_weekly_bars_from_daily(daily_bars)
        chain = await get_options_chain(
            session,
            ticker,
            dte_min=min(int(params["short_dte_min"]), int(params["long_dte_min"])),
            dte_max=max(int(params["short_dte_max"]), int(params["long_dte_max"])),
        )
        if not chain:
            return None

        current_price = float(daily_bars[-1]["c"])
        prev_close = float(daily_bars[-2]["c"]) if len(daily_bars) >= 2 else current_price
        change_pct = round(((current_price - prev_close) / prev_close) * 100, 2) if prev_close else 0.0

        daily_rsi = calculate_rsi(daily_bars, 14)
        weekly_rsi = calculate_rsi(weekly_bars, 14)
        hv20 = calculate_historical_volatility(daily_bars, 20)
        iv_metrics = _compute_iv_metrics(chain, current_price)
        atm_iv_pct = iv_metrics["atm_iv_pct"]
        iv_hv_ratio = round(atm_iv_pct / hv20, 2) if atm_iv_pct and hv20 else None
        trend = get_trend(daily_bars)
        rs20 = relative_strength_vs_benchmark(daily_bars, benchmark_bars, 20)
        avg_dollar_vol_30d = 0.0
        last_30 = daily_bars[-30:]
        if last_30:
            avg_dollar_vol_30d = sum((bar.get("v", 0) or 0) * (bar.get("vw") or bar.get("c") or 0) for bar in last_30) / len(last_30)

        support = get_nearest_support(
            daily_bars,
            current_price,
            proximity_pct=float(params["support_distance_max"]) * 1.5,
            min_touches=int(params["sr_min_touches"]),
            lookback_days=int(params["sr_lookback_days"]),
        )
        resistance = get_nearest_resistance(
            daily_bars,
            current_price,
            proximity_pct=float(params["resistance_distance_max"]) * 1.5,
            min_touches=int(params["sr_min_touches"]),
            lookback_days=int(params["sr_lookback_days"]),
        )
        wick_sup = has_wick_rejection(daily_bars, support["price"]) if support else False
        wick_res = has_wick_rejection(daily_bars, resistance["price"]) if resistance else False
        unusual = detect_unusual_activity(chain)
        skew = call_oi_skewed_at_resistance(chain, resistance["price"]) if resistance else False

        contracts = {
            "long_call": _select_contract(
                chain, "call",
                int(params["long_dte_min"]), int(params["long_dte_max"]),
                float(params["long_target_delta_min"]), float(params["long_target_delta_max"]),
            ),
            "long_put": _select_contract(
                chain, "put",
                int(params["long_dte_min"]), int(params["long_dte_max"]),
                float(params["long_target_delta_min"]), float(params["long_target_delta_max"]),
            ),
            "short_call": _select_contract(
                chain, "call",
                int(params["short_dte_min"]), int(params["short_dte_max"]),
                float(params["short_target_delta_min"]), float(params["short_target_delta_max"]),
            ),
            "short_put": _select_contract(
                chain, "put",
                int(params["short_dte_min"]), int(params["short_dte_max"]),
                float(params["short_target_delta_min"]), float(params["short_target_delta_max"]),
            ),
        }

        return MarketSnapshot(
            ticker=ticker,
            name=name,
            price=current_price,
            change_pct=change_pct,
            avg_dollar_vol_30d=round(avg_dollar_vol_30d, 2),
            daily_rsi=daily_rsi,
            weekly_rsi=weekly_rsi,
            hv20=hv20,
            relative_strength_20d=rs20,
            trend=trend,
            support=support,
            resistance=resistance,
            wick_rejection_support=wick_sup,
            wick_rejection_resistance=wick_res,
            iv_rank=iv_metrics["iv_rank"],
            atm_iv=atm_iv_pct,
            iv_hv_ratio=iv_hv_ratio,
            unusual_activity=unusual.get("unusual", False),
            put_call_ratio=unusual.get("put_call_ratio"),
            call_put_ratio=unusual.get("call_put_ratio"),
            call_oi_skewed_at_res=skew,
            contracts=contracts,
        )
    except Exception as exc:
        logger.warning(f"Failed to process {ticker}: {exc}")
        return None


def _rsi_diagnostics(results: List[MarketSnapshot]) -> Dict:
    weekly = [s.weekly_rsi for s in results if s.weekly_rsi is not None]
    daily = [s.daily_rsi for s in results if s.daily_rsi is not None]

    def _median(values: List[float]) -> Optional[float]:
        if not values:
            return None
        ordered = sorted(values)
        mid = len(ordered) // 2
        if len(ordered) % 2:
            return round(ordered[mid], 1)
        return round((ordered[mid - 1] + ordered[mid]) / 2, 1)

    return {
        "weekly_rsi_available": len(weekly),
        "weekly_rsi_min": round(min(weekly), 1) if weekly else None,
        "weekly_rsi_median": _median(weekly),
        "weekly_rsi_max": round(max(weekly), 1) if weekly else None,
        "daily_rsi_available": len(daily),
        "daily_rsi_min": round(min(daily), 1) if daily else None,
        "daily_rsi_median": _median(daily),
        "daily_rsi_max": round(max(daily), 1) if daily else None,
    }


async def run_scan(
    tickers: Optional[List[str]] = None,
    params: Optional[Dict] = None,
    progress_cb=None,
) -> Dict:
    if tickers is None:
        tickers = get_universe()

    if not os.getenv("POLYGON_API_KEY"):
        raise RuntimeError("POLYGON_API_KEY is not set")

    config = {**DEFAULT_PARAMS, **(params or {})}

    async def emit_progress(payload: Dict) -> None:
        if progress_cb is None:
            return
        result = progress_cb(payload)
        if inspect.isawaitable(result):
            await result

    await emit_progress({
        "phase": "scan",
        "percent": 0,
        "processed": 0,
        "total": len(tickers),
        "valid": 0,
        "message": f"Starting scan on {len(tickers)} tickers",
    })

    results: List[MarketSnapshot] = []

    async with aiohttp.ClientSession() as session:
        benchmark_bars = await get_daily_bars(session, "SPY", days=365)

        for i in range(0, len(tickers), BATCH_SIZE):
            batch = tickers[i:i + BATCH_SIZE]
            batch_results = await asyncio.gather(
                *[process_ticker(session, ticker, config, benchmark_bars) for ticker in batch],
                return_exceptions=True,
            )

            for item in batch_results:
                if isinstance(item, MarketSnapshot):
                    results.append(item)
                elif isinstance(item, Exception):
                    logger.warning(f"Batch exception: {item}")

            processed = min(i + BATCH_SIZE, len(tickers))
            percent = min(100, round((processed / len(tickers)) * 100)) if tickers else 100
            logger.info(f"Progress {percent}% - {len(results)} valid so far")
            await emit_progress({
                "phase": "scan",
                "percent": percent,
                "processed": processed,
                "total": len(tickers),
                "valid": len(results),
                "message": f"Progress {percent}% - {len(results)} valid snapshots",
            })

            if processed < len(tickers):
                await asyncio.sleep(BATCH_DELAY)

    ranked = build_strategy_diagnostics(results, config)
    ranked["scanned"] = len(results)
    ranked["rsi_diagnostics"] = _rsi_diagnostics(results)
    ranked["diagnostics"] = {
        "processed_stocks": len(results),
        "support_found": sum(1 for s in results if s.support is not None),
        "resistance_found": sum(1 for s in results if s.resistance is not None),
        "iv_rank_available": sum(1 for s in results if s.iv_rank is not None),
        "hv20_available": sum(1 for s in results if s.hv20 is not None),
        "long_call_contracts": sum(1 for s in results if s.contracts.get("long_call") is not None),
        "long_put_contracts": sum(1 for s in results if s.contracts.get("long_put") is not None),
        "short_call_contracts": sum(1 for s in results if s.contracts.get("short_call") is not None),
        "short_put_contracts": sum(1 for s in results if s.contracts.get("short_put") is not None),
    }
    ranked["scan_time"] = datetime.utcnow().isoformat() + "Z"
    ranked["universe_size"] = len(tickers)
    ranked["params_used"] = {key: config[key] for key in DEFAULT_PARAMS}

    await emit_progress({
        "phase": "scan",
        "percent": 100,
        "processed": len(tickers),
        "total": len(tickers),
        "valid": len(results),
        "message": f"Scan complete - {len(results)} valid snapshots",
    })
    return ranked
