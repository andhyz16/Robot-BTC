"""Robot 1: Multi-Timeframe Bitcoin Technical, Rolling VWAP & Volume-Breakout Robot."""

from __future__ import annotations

from typing import Dict, Tuple

import numpy as np
import pandas as pd

from core.indicators import (
    detect_candlestick_signal,
    detect_market_structure,
    detect_swing_levels,
    enrich_dataframe,
)
from core.models import MarketContext, RobotVote
from robots.base import BaseRobot


class TechnicalRobot(BaseRobot):
    """Analyzes multi-timeframe EMA stack, Rolling VWAP, crypto RSI regime, MACD, ADX, volume & structure."""

    name = "technical"
    display_name = "Robot Teknikal & VWAP"

    def _score_single_tf(self, df: pd.DataFrame) -> Tuple[float, Dict[str, object]]:
        enriched = enrich_dataframe(df)
        last = enriched.iloc[-1]
        prev = enriched.iloc[-2]

        close = float(last["close"])
        ema9 = float(last["ema_9"])
        ema21 = float(last["ema_21"])
        ema50 = float(last["ema_50"])
        ema200 = float(last["ema_200"])
        vwap = float(last["vwap_48"])
        atr_val = max(float(last["atr_14"]), close * 0.0005)

        # 1. EMA Trend Stack (-1 .. +1) — faster adaptation to crypto trend reversals
        ema_pts = 0.0
        ema_pts += 0.32 if ema9 > ema21 else -0.32
        ema_pts += 0.32 if ema21 > ema50 else -0.32
        ema_pts += 0.24 if close > ema50 else -0.24
        ema_pts += 0.12 if close > ema200 else -0.12

        adx_val = float(last["adx_14"])
        strong_bull_stack = (ema9 > ema21 > ema50) and (adx_val >= 24.0)
        strong_bear_stack = (ema9 < ema21 < ema50) and (adx_val >= 24.0)

        # 2. Rolling VWAP Institutional Anchor (-1 .. +1)
        vwap_z = (close - vwap) / atr_val
        if 0.05 <= vwap_z <= 2.5:
            vwap_score = min(1.0, 0.38 + 0.32 * vwap_z)
        elif -2.5 <= vwap_z <= -0.05:
            vwap_score = max(-1.0, -0.38 + 0.32 * vwap_z)
        elif vwap_z > 2.5:
            # In a raging BTC bull trend, staying far above VWAP is breakout strength, NOT a short signal
            vwap_score = 0.35 if strong_bull_stack else 0.0
        elif vwap_z < -2.5:
            vwap_score = -0.35 if strong_bear_stack else 0.0
        else:
            vwap_score = float(np.clip(vwap_z * 0.3, -1.0, 1.0))

        # 3. MACD Momentum (-1 .. +1)
        macd_h = float(last["macd_hist"])
        prev_h = float(prev["macd_hist"])
        macd_l = float(last["macd"])
        macd_s = float(last["macd_signal"])
        macd_score = 0.0
        macd_score += 0.50 if macd_l > macd_s else -0.50
        macd_score += 0.30 if macd_h > 0 else -0.30
        macd_score += 0.20 if macd_h > prev_h else -0.20

        # 4. Crypto-calibrated RSI (do NOT fight strong BTC breakouts at RSI 73-85)
        rsi_val = float(last["rsi_14"])
        if 53.0 <= rsi_val <= 74.0:
            rsi_score = 0.72
        elif 26.0 <= rsi_val <= 47.0:
            rsi_score = -0.72
        elif rsi_val > 74.0:
            rsi_score = 0.35 if strong_bull_stack else 0.0
        elif rsi_val < 26.0:
            rsi_score = -0.35 if strong_bear_stack else 0.0
        else:
            rsi_score = (rsi_val - 50.0) / 25.0

        # 5. ADX & Directional Index (-1 .. +1)
        pdi = float(last["plus_di"])
        mdi = float(last["minus_di"])
        di_diff = (pdi - mdi) / max(pdi + mdi, 1.0)
        trend_amp = min(1.0, max(0.35, adx_val / 28.0))
        adx_score = float(np.clip(di_diff * 1.45 * trend_amp, -1.0, 1.0))

        # 6. Volume-confirmed Breakout, OBV Flow & Stochastic
        vol_ratio = float(last["vol_ratio"])
        body_ratio = float(last["body_ratio"])
        stoch_k = float(last["stoch_k"])
        stoch_d = float(last["stoch_d"])
        signed_vol = np.sign(enriched["close"].diff().fillna(0.0)) * enriched["volume"]
        obv_fast = signed_vol.rolling(8, min_periods=1).sum().iloc[-1]
        obv_slow = signed_vol.rolling(24, min_periods=1).sum().iloc[-1]
        osc_score = 0.0
        if stoch_k > stoch_d and stoch_k < 85.0:
            osc_score += 0.35
        elif stoch_k < stoch_d and stoch_k > 15.0:
            osc_score -= 0.35
        if obv_fast > 0 and obv_slow > 0:
            osc_score += 0.25
        elif obv_fast < 0 and obv_slow < 0:
            osc_score -= 0.25
        if vol_ratio >= 1.35 and abs(body_ratio) >= 0.45:
            osc_score += 0.40 if body_ratio > 0 else -0.40
        osc_score = float(np.clip(osc_score, -1.0, 1.0))

        # 7. Market Structure & Candlestick Pattern
        struct = detect_market_structure(enriched, lookback=32)
        candle = detect_candlestick_signal(enriched)
        support, resistance = detect_swing_levels(enriched, lookback=45)

        total_score = (
            0.25 * ema_pts
            + 0.14 * vwap_score
            + 0.17 * macd_score
            + 0.12 * rsi_score
            + 0.12 * adx_score
            + 0.07 * osc_score
            + 0.09 * float(struct["score"])
            + 0.04 * float(candle["score"])
        )
        total_score = float(np.clip(total_score, -1.0, 1.0))

        meta = {
            "score": round(total_score, 3),
            "rsi_14": round(rsi_val, 1),
            "adx_14": round(adx_val, 1),
            "vwap_48": round(vwap, 2),
            "vs_vwap": "ABOVE" if close >= vwap else "BELOW",
            "ema_trend": "BULL" if ema_pts > 0.15 else ("BEAR" if ema_pts < -0.15 else "FLAT"),
            "structure": struct["structure"],
            "candle_pattern": candle["pattern"],
            "vol_ratio": round(vol_ratio, 2),
            "support": support,
            "resistance": resistance,
            "atr_14": round(atr_val, 2),
        }
        return total_score, meta

    def analyze(self, context: MarketContext) -> RobotVote:
        tf_weights = [
            (context.primary_tf, 0.42),
            (context.trend_tf, 0.40),
            (context.confirm_tf, 0.18),
        ]

        weighted_sum = 0.0
        weight_total = 0.0
        tf_scores = []
        details: Dict[str, object] = {}

        for tf, w in tf_weights:
            df = context.candles.get(tf)
            if df is None or len(df) < 40:
                continue
            sc, meta = self._score_single_tf(df)
            weighted_sum += sc * w
            weight_total += w
            tf_scores.append(sc)
            details[tf] = meta

        if weight_total == 0.0:
            return self.build_vote(
                score=0.0,
                strength=0.2,
                available=False,
                summary="Data candle BTC teknikal tidak mencukupi.",
            )

        composite = weighted_sum / weight_total

        all_bull = all(s > 0.15 for s in tf_scores)
        all_bear = all(s < -0.15 for s in tf_scores)
        if len(tf_scores) >= 2 and (all_bull or all_bear):
            composite = float(np.clip(composite * 1.18, -1.0, 1.0))
            confluence_note = "Selaras penuh antar-TF"
            strength = 1.0
        elif len(tf_scores) >= 2 and (max(tf_scores) > 0.20 and min(tf_scores) < -0.20):
            composite *= 0.72
            confluence_note = "Konflik arah antar-TF"
            strength = 0.70
        else:
            confluence_note = "Konfluensi moderat"
            strength = 0.85

        p_meta = details.get(context.primary_tf, {})
        t_meta = details.get(context.trend_tf, {})
        summary = (
            f"{confluence_note} | {context.primary_tf}: {p_meta.get('ema_trend', '?')} / VWAP {p_meta.get('vs_vwap', '?')} "
            f"(RSI {p_meta.get('rsi_14', '?')}, ADX {p_meta.get('adx_14', '?')}) | "
            f"{context.trend_tf}: {t_meta.get('ema_trend', '?')}"
        )
        details["confluence"] = confluence_note
        return self.build_vote(score=composite, strength=strength, summary=summary, details=details)
