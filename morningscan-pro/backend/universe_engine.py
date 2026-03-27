from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import parse_qs, urlparse

import aiohttp

from defaults_store import DEFAULT_PARAMS
from env_config import ensure_env_loaded

ensure_env_loaded()

logger = logging.getLogger(__name__)

POLYGON_BASE = "https://api.polygon.io"
CACHE_FILE = Path(__file__).resolve().with_name("universe_cache.json")


def _api_key() -> str:
    key = os.getenv("POLYGON_API_KEY", "")
    if not key:
        raise RuntimeError("POLYGON_API_KEY environment variable is not set")
    return key


async def _get(session: aiohttp.ClientSession, url: str, params: Optional[Dict] = None) -> Dict:
    payload = dict(params or {})
    payload["apiKey"] = _api_key()
    try:
        async with session.get(url, params=payload, timeout=aiohttp.ClientTimeout(total=20)) as response:
            if response.status != 200:
                text = await response.text()
                logger.error(f"Polygon {response.status}: {url} -> {text[:200]}")
                return {}
            return await response.json()
    except asyncio.TimeoutError:
        logger.warning(f"Timeout: {url}")
        return {}
    except Exception as exc:
        logger.warning(f"Request error {url}: {exc}")
        return {}


async def _fetch_screener_page(
    session: aiohttp.ClientSession,
    min_market_cap: float,
    cursor: Optional[str] = None,
) -> Dict:
    params = {
        "market": "stocks",
        "locale": "us",
        "active": "true",
        "market_cap.gte": int(min_market_cap),
        "limit": 1000,
    }
    if cursor:
        params["cursor"] = cursor
    return await _get(session, f"{POLYGON_BASE}/v3/reference/tickers", params)


async def _get_30d_stock_metrics(session: aiohttp.ClientSession, ticker: str) -> Dict:
    date_to = datetime.utcnow().date()
    date_from = date_to - timedelta(days=60)
    url = f"{POLYGON_BASE}/v2/aggs/ticker/{ticker}/range/1/day/{date_from.isoformat()}/{date_to.isoformat()}"
    data = await _get(session, url, {"adjusted": "true", "sort": "desc", "limit": 60})
    bars = data.get("results", []) or []
    if not bars:
        return {}

    valid = []
    for bar in bars:
        close = bar.get("c") or 0
        vwap = bar.get("vw") or close or 0
        volume = bar.get("v", 0) or 0
        if close <= 0 or volume <= 0:
            continue
        valid.append({
            "close": float(close),
            "dollar_vol": float(volume) * float(vwap),
        })

    if not valid:
        return {}

    last_30 = valid[:30]
    avg_dollar_vol = sum(row["dollar_vol"] for row in last_30) / len(last_30)
    return {
        "price": last_30[0]["close"],
        "avg_dollar_vol_30d": avg_dollar_vol,
    }


async def stage1_screen(
    session: aiohttp.ClientSession,
    min_market_cap_b: float,
    min_dollar_vol_m: float,
    min_price: float,
    progress_cb=None,
) -> List[Dict]:
    async def emit(payload: Dict) -> None:
        if progress_cb is None:
            return
        result = progress_cb(payload)
        if inspect.isawaitable(result):
            await result

    candidates = []
    cursor = None
    page = 0
    min_market_cap = min_market_cap_b * 1_000_000_000
    min_dollar_vol = min_dollar_vol_m * 1_000_000

    await emit({"stage": "stage1", "percent": 0, "qualified": 0, "candidates": 0, "message": "Stage 1 starting"})

    while True:
        data = await _fetch_screener_page(session, min_market_cap, cursor)
        results = data.get("results", []) or []
        if not results:
            break

        for row in results:
            ticker = row.get("ticker")
            if not ticker:
                continue
            if row.get("type") not in ("CS", "ETF", "ETV", None):
                continue
            candidates.append({
                "ticker": ticker,
                "name": row.get("name", ticker),
                "market_cap": row.get("market_cap", 0) or 0,
            })

        page += 1
        next_url = data.get("next_url", "")
        if next_url:
            cursor = parse_qs(urlparse(next_url).query).get("cursor", [None])[0]
        else:
            cursor = None

        logger.info(f"Stage 1 page {page}: {len(results)} tickers, {len(candidates)} total")
        if not cursor or page >= 10:
            break
        await asyncio.sleep(0.2)

    qualified = []
    batch_size = 40

    for idx in range(0, len(candidates), batch_size):
        batch = candidates[idx: idx + batch_size]
        metrics = await asyncio.gather(
            *[_get_30d_stock_metrics(session, item["ticker"]) for item in batch],
            return_exceptions=True,
        )
        for item, metric in zip(batch, metrics):
            if isinstance(metric, Exception) or not metric:
                continue
            if metric["price"] < min_price or metric["avg_dollar_vol_30d"] < min_dollar_vol:
                continue
            qualified.append({
                **item,
                "price": round(metric["price"], 2),
                "avg_dollar_vol_30d": round(metric["avg_dollar_vol_30d"], 2),
            })

        percent = min(100, round((min(idx + batch_size, len(candidates)) / max(len(candidates), 1)) * 100))
        message = f"Stage 1 30-day volume check {percent}%: {len(qualified)} qualified so far"
        logger.info(message)
        await emit({
            "stage": "stage1",
            "percent": percent,
            "qualified": len(qualified),
            "candidates": len(candidates),
            "message": message,
        })
        await asyncio.sleep(0.3)

    logger.info(f"Stage 1 final: {len(qualified)} tickers qualified")
    return qualified


async def _get_options_profile(
    session: aiohttp.ClientSession,
    ticker: str,
    current_price: float,
    dte_min: int,
    dte_max: int,
) -> Dict:
    exp_from = (datetime.utcnow().date() + timedelta(days=dte_min)).isoformat()
    exp_to = (datetime.utcnow().date() + timedelta(days=dte_max)).isoformat()
    data = await _get(
        session,
        f"{POLYGON_BASE}/v3/snapshot/options/{ticker}",
        {
            "expiration_date.gte": exp_from,
            "expiration_date.lte": exp_to,
            "limit": 200,
        },
    )
    chain = data.get("results", []) or []
    if not chain:
        return {}

    ivs = []
    atm_oi = 0
    for opt in chain:
        details = opt.get("details") or {}
        strike = details.get("strike_price")
        iv = opt.get("implied_volatility")
        oi = int(opt.get("open_interest", 0) or 0)
        if strike and current_price and abs(float(strike) - current_price) / current_price < 0.04:
            atm_oi += oi
            if iv and iv > 0:
                ivs.append(float(iv))

    if not ivs:
        return {}

    return {
        "iv_30d": round((sum(ivs) / len(ivs)) * 100, 2),
        "atm_oi": atm_oi,
    }


async def stage2_options_filter(
    session: aiohttp.ClientSession,
    candidates: List[Dict],
    min_iv_pct: float,
    universe_size: int,
    dte_min: int,
    dte_max: int,
    progress_cb=None,
) -> List[str]:
    async def emit(payload: Dict) -> None:
        if progress_cb is None:
            return
        result = progress_cb(payload)
        if inspect.isawaitable(result):
            await result

    await emit({
        "stage": "stage2",
        "percent": 0,
        "qualified": 0,
        "candidates": len(candidates),
        "message": f"Stage 2 starting on {len(candidates)} tickers",
    })

    qualified = []
    batch_size = 20
    for idx in range(0, len(candidates), batch_size):
        batch = candidates[idx: idx + batch_size]
        profiles = await asyncio.gather(
            *[_get_options_profile(session, item["ticker"], item["price"], dte_min, dte_max) for item in batch],
            return_exceptions=True,
        )

        for item, profile in zip(batch, profiles):
            if isinstance(profile, Exception) or not profile:
                continue
            if profile["iv_30d"] < min_iv_pct:
                continue
            qualified.append({
                **item,
                "iv_30d": profile["iv_30d"],
                "atm_oi": profile["atm_oi"],
            })

        percent = min(100, round((min(idx + batch_size, len(candidates)) / max(len(candidates), 1)) * 100))
        message = f"Stage 2 {percent}%: {len(qualified)} IV-qualified so far"
        logger.info(message)
        await emit({
            "stage": "stage2",
            "percent": percent,
            "qualified": len(qualified),
            "candidates": len(candidates),
            "message": message,
        })
        await asyncio.sleep(0.6)

    qualified.sort(key=lambda item: (item["avg_dollar_vol_30d"], item["atm_oi"], item["iv_30d"]), reverse=True)
    top = qualified[:universe_size]
    logger.info(f"Stage 2 complete: {len(top)} tickers in final universe")
    return [item["ticker"] for item in top]


async def build_universe(params: Optional[Dict] = None) -> Dict:
    config = {**DEFAULT_PARAMS, **(params or {})}
    progress_cb = config.get("_progress_cb")
    start = datetime.utcnow()

    async with aiohttp.ClientSession() as session:
        stage1 = await stage1_screen(
            session,
            float(config["universe_min_market_cap_b"]),
            float(config["universe_min_dollar_vol_m"]),
            float(config["universe_min_price"]),
            progress_cb=progress_cb,
        )
        if not stage1:
            return {"error": "Stage 1 returned no candidates", "tickers": []}

        tickers = await stage2_options_filter(
            session,
            stage1,
            float(config["universe_min_iv_pct"]),
            int(config["universe_size"]),
            min(30, int(config["short_dte_min"])),
            min(60, int(config["long_dte_max"])),
            progress_cb=progress_cb,
        )

    elapsed = (datetime.utcnow() - start).total_seconds()
    result = {
        "tickers": tickers,
        "count": len(tickers),
        "built_at": datetime.utcnow().isoformat() + "Z",
        "elapsed_seconds": round(elapsed, 1),
        "params": {
            "universe_min_market_cap_b": config["universe_min_market_cap_b"],
            "universe_min_dollar_vol_m": config["universe_min_dollar_vol_m"],
            "universe_min_iv_pct": config["universe_min_iv_pct"],
            "universe_min_price": config["universe_min_price"],
            "universe_size": config["universe_size"],
        },
        "stage1_candidates": len(stage1),
    }

    CACHE_FILE.write_text(json.dumps(result, indent=2))

    if progress_cb is not None:
        response = progress_cb({
            "stage": "complete",
            "percent": 100,
            "qualified": len(tickers),
            "candidates": len(stage1),
            "message": f"Universe refresh complete - {len(tickers)} tickers",
        })
        if inspect.isawaitable(response):
            await response

    return result


def load_cached_universe() -> List[str]:
    try:
        data = json.loads(CACHE_FILE.read_text())
    except Exception:
        return []
    return data.get("tickers", [])


def get_cache_metadata() -> Dict:
    try:
        data = json.loads(CACHE_FILE.read_text())
    except Exception:
        return {"built_at": None, "count": 0}
    return {
        "built_at": data.get("built_at"),
        "count": data.get("count", 0),
        "elapsed_s": data.get("elapsed_seconds"),
        "params": data.get("params", {}),
        "stage1_candidates": data.get("stage1_candidates", 0),
    }
