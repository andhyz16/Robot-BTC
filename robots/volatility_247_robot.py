"""Robot 7: 24/7 Crypto Session Liquidity, Weekend CME-Gap Guard, BB Squeeze & Flash-Crash Filter."""

from __future__ import annotations

from datetime import datetime
from typing import Tuple

import numpy as np

from core.indicators import enrich_dataframe
from core.models import MarketContext, RobotVote
from robots.base import BaseRobot


class Volatility247Robot(BaseRobot):
    """
    Bitcoin trades 24/7 with distinct liquidity regimes:
      - US ETF / Wall Street (Mon-Fri 13:00-20:00 UTC): Highest institutional flow (IBIT/FBTC)
      - EU / London (Mon-Fri 07:00-13:00 UTC): Clean directional trend continuation
      - Asia / Tokyo-HK (Mon-Fri 00:00-07:00 UTC): Active crypto exchange retail/whale moves
      - Late US / Pacific (Mon-Fri 20:00-24:00 UTC): Moderate liquidity
      - Weekend Liquidity (Sat-Sun UTC): Thinner orderbooks & CME Futures Gap fakeout risk!
    Also detects Bollinger Squeeze and vetoes Flash-Crash / Extreme ATR (> 3.2x avg) spikes.
    """

    name = "volatility_247"
    display_name = "Robot Volatilitas 24/7"

    def _classify_crypto_session(self, dt_utc: datetime) -> Tuple[str, float, bool]:
        dow = dt_utc.weekday()  # 5 = Saturday, 6 = Sunday
        hour = dt_utc.hour
        if dow >= 5:
            # Sunday evening UTC (21:00-23:59) right before CME futures reopen is especially tricky
            if dow == 6 and hour >= 20:
                return "WEEKEND_CME_PREOPEN", 0.50, True
            return "WEEKEND_247_THIN", 0.62, True

        if 13 <= hour < 20:
            return "US_ETF_WALLSTREET", 1.00, False
        if 7 <= hour < 13:
            return "EUROPE_LONDON", 0.88, False
        if 0 <= hour < 7:
            return "ASIA_TOKYO_HK", 0.80, False
        return "LATE_US_ASIA_HANDOFF", 0.72, False

    def analyze(self, context: MarketContext) -> RobotVote:
        df = context.candles.get(context.primary_tf)
        if df is None or len(df) < 40:
            return self.build_vote(
                score=0.0,
                strength=0.25,
                available=False,
                summary="Data volatilitas BTC tidak mencukupi.",
            )

        enriched = enrich_dataframe(df)
        last = enriched.iloc[-1]
        close = float(last["close"])
        atr_now = float(last["atr_14"])
        atr_avg = float(enriched["atr_14"].tail(50).mean())
        atr_ratio = atr_now / max(atr_avg, 1e-6)
        atr_pct = (atr_now / max(close, 1.0)) * 100.0

        bb_width = float(last["bb_width"])
        bb_width_avg = float(enriched["bb_width"].tail(50).mean())
        squeeze = bb_width < (bb_width_avg * 0.70)

        session_name, session_quality, is_weekend = self._classify_crypto_session(context.timestamp_utc)

        ret_3 = float(last["ret_3"])
        body = float(last["body_ratio"])
        vol_ratio = float(last["vol_ratio"])
        single_bar_range_pct = ((float(last["high"]) - float(last["low"])) / max(close, 1.0)) * 100.0

        impulse = float(np.tanh(ret_3 * 120.0) * 0.65 + body * 0.35)
        if vol_ratio > 1.30:
            impulse *= 1.15
        if squeeze:
            impulse *= 0.45

        score = float(np.clip(impulse * session_quality, -1.0, 1.0))

        veto = False
        veto_reason = ""
        if is_weekend and not self.config.allow_weekend_trading:
            veto = True
            veto_reason = f"Mode Weekend ({session_name}): ALLOW_WEEKEND_TRADING=false"
        elif atr_ratio > 3.2 or single_bar_range_pct > 3.8:
            veto = True
            veto_reason = (
                f"Flash Volatility Ekstrem (ATR {atr_ratio:.1f}x avg, bar {single_bar_range_pct:.1f}%): "
                "risiko slippage & stop-hunt ekstrem"
            )

        regime = "SQUEEZE" if squeeze else ("HIGH_VOL" if atr_ratio > 1.45 else "NORMAL_VOL")
        summary = (
            f"Sesi {session_name} | {regime} (ATR ${atr_now:,.0f} / {atr_pct:.2f}%, {atr_ratio:.2f}x avg) "
            f"| Spread ${context.spread_usd:.1f}"
        )

        return self.build_vote(
            score=score,
            strength=session_quality,
            available=True,
            veto_trade=veto,
            veto_reason=veto_reason,
            summary=summary,
            details={
                "session": session_name,
                "session_quality": session_quality,
                "is_weekend": is_weekend,
                "regime": regime,
                "atr_14": round(atr_now, 2),
                "atr_pct": round(atr_pct, 3),
                "atr_ratio": round(atr_ratio, 2),
                "single_bar_range_pct": round(single_bar_range_pct, 2),
                "bb_squeeze": squeeze,
                "vol_ratio": round(vol_ratio, 2),
                "spread_usd": context.spread_usd,
            },
        )
