"""Robot 5: Crypto Cross-Market Correlation (ETH/NASDAQ/DXY/VIX/Gold) + USD Macro News Blackout."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests

from core.indicators import ema, rsi
from core.models import MarketContext, RobotVote
from robots.base import BaseRobot

logger = logging.getLogger(__name__)

# Expected correlation sign with Bitcoin (BTCUSD) and relative weight
BTC_CORRELATION_CONFIG = {
    "ETH": (+1.0, 0.30),    # Ethereum rising -> broad crypto risk-on confirmation
    "NDX": (+1.0, 0.28),    # NASDAQ rising -> US tech / liquidity tailwind for BTC
    "DXY": (-1.0, 0.22),    # US Dollar weakening -> bullish for BTC
    "VIX": (-1.0, 0.12),    # VIX spiking -> short-term risk-off pressure on BTC (opposite of Gold!)
    "GOLD": (+1.0, 0.08),   # Macro hard-asset liquidity confirmation
}

CALENDAR_URLS = [
    "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
]

# USD events that trigger violent Bitcoin volatility spikes
BTC_MACRO_BLACKOUT_KEYWORDS = (
    "cpi",
    "core pce",
    "fomc",
    "federal funds rate",
    "interest rate",
    "powell",
    "non-farm",
    "nfp",
    "gdp",
    "ppi",
)


class CryptoMacroRobot(BaseRobot):
    """Combines BTC cross-market macro correlations with a High-Impact USD News Blackout safety filter."""

    name = "crypto_macro"
    display_name = "Robot Korelasi & Makro"

    def __init__(self, config):
        super().__init__(config)
        self._cache_events: List[Dict[str, Any]] = []
        self._cache_time: Optional[datetime] = None

    def _asset_momentum(self, df: pd.DataFrame) -> float:
        close = df["close"]
        e9 = float(ema(close, 9).iloc[-1])
        e21 = float(ema(close, 21).iloc[-1])
        last_c = float(close.iloc[-1])
        ret_6 = float((last_c / close.iloc[-min(7, len(close))]) - 1.0)
        ret_24 = float((last_c / close.iloc[-min(25, len(close))]) - 1.0)
        r = float(rsi(close, 14).iloc[-1])

        ema_signal = 0.5 if e9 > e21 else -0.5
        ret_signal = float(np.tanh((ret_6 * 95.0) + (ret_24 * 45.0)))
        rsi_signal = float(np.clip((r - 50.0) / 25.0, -1.0, 1.0))

        return float(np.clip(0.40 * ema_signal + 0.40 * ret_signal + 0.20 * rsi_signal, -1.0, 1.0))

    def _fetch_macro_calendar(self, allow_network: bool) -> List[Dict[str, Any]]:
        now = datetime.now(timezone.utc)
        if self._cache_time and (now - self._cache_time) < timedelta(minutes=30) and self._cache_events:
            return self._cache_events
        if not allow_network:
            return []

        for url in CALENDAR_URLS:
            try:
                resp = requests.get(url, timeout=6, headers={"User-Agent": "BitcoinAI-TradingBot/1.0"})
                if resp.status_code == 200:
                    data = resp.json()
                    if isinstance(data, list):
                        self._cache_events = data
                        self._cache_time = now
                        return data
            except Exception as exc:
                logger.debug("USD calendar fetch failed: %s", exc)
        return []

    def _check_macro_blackout(
        self, now_utc: datetime, allow_network: bool
    ) -> Tuple[List[Dict[str, Any]], List[str]]:
        events = self._fetch_macro_calendar(allow_network=allow_network)
        imminent: List[Dict[str, Any]] = []
        upcoming_6h: List[str] = []
        blackout_min = self.config.news_blackout_minutes

        for ev in events:
            if str(ev.get("country", "")).upper() != "USD":
                continue
            title = str(ev.get("title", ""))
            impact = str(ev.get("impact", "")).lower()
            raw_date = str(ev.get("date", ""))
            try:
                ev_time = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                if ev_time.tzinfo is None:
                    ev_time = ev_time.replace(tzinfo=timezone.utc)
                ev_time = ev_time.astimezone(timezone.utc)
            except ValueError:
                continue

            diff_min = (ev_time - now_utc).total_seconds() / 60.0
            low_t = title.lower()
            is_btc_critical = impact == "high" or any(kw in low_t for kw in BTC_MACRO_BLACKOUT_KEYWORDS)
            if not is_btc_critical:
                continue

            if abs(diff_min) <= blackout_min:
                imminent.append(
                    {"title": title, "minutes_to_event": round(diff_min, 1), "impact": impact}
                )
            if 0 < diff_min <= 360:
                upcoming_6h.append(f"{title} ({int(diff_min)}m)")

        return imminent, upcoming_6h

    def analyze(self, context: MarketContext) -> RobotVote:
        allow_net = context.data_source != "synthetic_demo"
        imminent_high, upcoming_6h = self._check_macro_blackout(context.timestamp_utc, allow_network=allow_net)

        veto = len(imminent_high) > 0
        veto_reason = ""
        if veto:
            names = ", ".join(f"{x['title']} ({x['minutes_to_event']:+.0f}m)" for x in imminent_high[:2])
            veto_reason = f"Macro USD Blackout (FOMC/CPI/NFP): {names}"

        if not context.intermarket:
            return self.build_vote(
                score=0.0,
                strength=0.30,
                available=veto,
                veto_trade=veto,
                veto_reason=veto_reason,
                summary=f"[NEWS FILTER] {veto_reason}" if veto else "Data korelasi ETH/NASDAQ/DXY tidak tersedia.",
                details={"imminent_high_impact": imminent_high, "upcoming_6h": upcoming_6h},
            )

        weighted_btc_score = 0.0
        total_weight = 0.0
        assets_meta: Dict[str, Any] = {}
        notes: List[str] = []

        # On weekends (Sat/Sun UTC), TradFi markets (NDX/DXY/VIX/GOLD) are closed/frozen on Friday's close.
        # Only score live 24/7 ETH on weekends so stale Friday bearish candles don't bias BTC all weekend!
        is_weekend = context.timestamp_utc.weekday() >= 5
        tradfi_assets = {"NDX", "DXY", "VIX", "GOLD"}

        for asset, (btc_sign, weight) in BTC_CORRELATION_CONFIG.items():
            if is_weekend and asset in tradfi_assets:
                continue
            df = context.intermarket.get(asset)
            if df is None or len(df) < 20:
                continue
            mom = self._asset_momentum(df)
            btc_impact = float(np.clip(mom * btc_sign, -1.0, 1.0))
            weighted_btc_score += btc_impact * weight
            total_weight += weight

            last_price = round(float(df["close"].iloc[-1]), 2)
            pct_24 = round(
                ((float(df["close"].iloc[-1]) / float(df["close"].iloc[-min(24, len(df))])) - 1.0) * 100.0, 2
            )
            assets_meta[asset] = {
                "price": last_price,
                "change_24b_pct": pct_24,
                "asset_momentum": round(mom, 3),
                "btc_impact": round(btc_impact, 3),
            }
            trend_lbl = "naik" if mom > 0.1 else ("turun" if mom < -0.1 else "datar")
            notes.append(f"{asset} {trend_lbl} ({pct_24:+.1f}%)")

        if total_weight == 0.0:
            return self.build_vote(
                score=0.0,
                strength=0.25,
                available=False,
                veto_trade=veto,
                veto_reason=veto_reason,
                summary="Data korelasi kripto/makro tidak memadai.",
            )

        score = float(np.clip(weighted_btc_score / total_weight, -1.0, 1.0))
        strength = min(1.0, 0.55 + 0.45 * total_weight)
        summary = " | ".join(notes[:4])
        if veto:
            summary = f"[MACRO VETO] {veto_reason} | {summary}"
        elif upcoming_6h:
            summary += f" | Jadwal USD: {upcoming_6h[0]}"

        return self.build_vote(
            score=score,
            strength=strength,
            available=True,
            veto_trade=veto,
            veto_reason=veto_reason,
            summary=summary,
            details={
                "assets": assets_meta,
                "imminent_high_impact": imminent_high,
                "upcoming_6h": upcoming_6h,
            },
        )
