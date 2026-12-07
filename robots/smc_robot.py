"""Robot 3: Smart Money Concepts (SMC), Liquidation Sweeps & Psychological Round-Number Hunter for BTC."""

from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

from core.indicators import adx, atr, nearest_psychological_level
from core.models import MarketContext, RobotVote
from robots.base import BaseRobot


class SMCLiquidityRobot(BaseRobot):
    """
    Detects institutional Smart Money & Liquidation hunting patterns on Bitcoin:
      1. Stop-Hunt / Liquidation Sweeps above swing highs or below swing lows
      2. Fair Value Gaps (FVG) & mitigation zones (scaled to BTC ATR)
      3. Institutional Order Blocks before displacement candles
      4. Dealing Range Premium / Discount zone on trend TF
      5. Psychological $1,000 / $5,000 Round-Number Liquidity Magnets
    """

    name = "smc_liquidity"
    display_name = "Robot SMC & Likuidasi"

    def _detect_liquidity_sweep(self, df: pd.DataFrame) -> Tuple[float, str]:
        if len(df) < 30:
            return 0.0, "NONE"

        recent = df.tail(5)
        prior = df.iloc[-30:-5]
        prior_high = float(prior["high"].max())
        prior_low = float(prior["low"].min())

        for idx in range(-3, 0):
            bar = recent.iloc[idx]
            h, l, c, o = float(bar["high"]), float(bar["low"]), float(bar["close"]), float(bar["open"])
            if h > prior_high and c < prior_high and c < o:
                return -0.85, f"SHORT_LIQ_SWEEP (${prior_high:,.0f})"
            if l < prior_low and c > prior_low and c > o:
                return +0.85, f"LONG_LIQ_SWEEP (${prior_low:,.0f})"

        return 0.0, "NONE"

    def _detect_fvg(self, df: pd.DataFrame, atr_val: float) -> Tuple[float, str]:
        if len(df) < 25:
            return 0.0, "NONE"

        window = df.tail(25)
        highs = window["high"].values
        lows = window["low"].values
        last_close = float(window["close"].iloc[-1])
        min_gap = max(last_close * 0.0004, atr_val * 0.25)

        bull_fvgs: List[Tuple[float, float]] = []
        bear_fvgs: List[Tuple[float, float]] = []

        for i in range(2, len(window) - 1):
            if lows[i] - highs[i - 2] >= min_gap:
                bull_fvgs.append((float(highs[i - 2]), float(lows[i])))
            if lows[i - 2] - highs[i] >= min_gap:
                bear_fvgs.append((float(highs[i]), float(lows[i - 2])))

        if bull_fvgs:
            z_low, z_high = bull_fvgs[-1]
            if z_low - 0.3 * atr_val <= last_close <= z_high + 0.5 * atr_val:
                return +0.65, f"BULL_FVG (${z_low:,.0f}-${z_high:,.0f})"
        if bear_fvgs:
            z_low, z_high = bear_fvgs[-1]
            if z_low - 0.5 * atr_val <= last_close <= z_high + 0.3 * atr_val:
                return -0.65, f"BEAR_FVG (${z_low:,.0f}-${z_high:,.0f})"

        diff = len(bull_fvgs) - len(bear_fvgs)
        if diff >= 2:
            return +0.30, f"BULL_FVG_DOM ({len(bull_fvgs)}v{len(bear_fvgs)})"
        if diff <= -2:
            return -0.30, f"BEAR_FVG_DOM ({len(bear_fvgs)}v{len(bull_fvgs)})"
        return 0.0, "NONE"

    def _detect_order_block(self, df: pd.DataFrame, atr_val: float) -> Tuple[float, str]:
        if len(df) < 30:
            return 0.0, "NONE"

        window = df.tail(30)
        last_close = float(window["close"].iloc[-1])
        bull_ob = None
        bear_ob = None

        for i in range(1, len(window) - 2):
            prev = window.iloc[i - 1]
            disp = window.iloc[i]
            disp_body = float(disp["close"] - disp["open"])
            if disp_body >= atr_val * 1.15 and float(prev["close"]) < float(prev["open"]):
                bull_ob = (float(prev["low"]), float(prev["high"]))
            if (-disp_body) >= atr_val * 1.15 and float(prev["close"]) > float(prev["open"]):
                bear_ob = (float(prev["low"]), float(prev["high"]))

        if bull_ob and (bull_ob[0] - 0.25 * atr_val <= last_close <= bull_ob[1] + 0.35 * atr_val):
            return +0.70, f"BULL_OB (${bull_ob[0]:,.0f}-${bull_ob[1]:,.0f})"
        if bear_ob and (bear_ob[0] - 0.35 * atr_val <= last_close <= bear_ob[1] + 0.25 * atr_val):
            return -0.70, f"BEAR_OB (${bear_ob[0]:,.0f}-${bear_ob[1]:,.0f})"
        return 0.0, "NONE"

    def _dealing_range_position(self, df: pd.DataFrame) -> Tuple[float, float, str]:
        window = df.tail(60)
        rng_high = float(window["high"].max())
        rng_low = float(window["low"].min())
        last_close = float(window["close"].iloc[-1])
        pos_pct = ((last_close - rng_low) / max(rng_high - rng_low, 1e-6)) * 100.0

        # Do NOT emit counter-trend DEEP_PREMIUM SELL / DEEP_DISCOUNT BUY during a strong breakout trend
        adx_val = float(adx(df, 14)[0].iloc[-1]) if len(df) >= 20 else 20.0
        damp = 0.25 if adx_val >= 26.0 else 1.0

        if pos_pct <= 32.0:
            return +0.55 * damp, round(pos_pct, 1), "DEEP_DISCOUNT"
        if pos_pct >= 68.0:
            return -0.55 * damp, round(pos_pct, 1), "DEEP_PREMIUM"
        if pos_pct <= 45.0:
            return +0.20 * damp, round(pos_pct, 1), "DISCOUNT"
        if pos_pct >= 55.0:
            return -0.20 * damp, round(pos_pct, 1), "PREMIUM"
        return 0.0, round(pos_pct, 1), "EQUILIBRIUM"

    def analyze(self, context: MarketContext) -> RobotVote:
        p_df = context.candles.get(context.primary_tf)
        h_df = context.candles.get(context.trend_tf)
        if p_df is None or len(p_df) < 35:
            return self.build_vote(
                score=0.0,
                strength=0.2,
                available=False,
                summary="Data candle BTC tidak mencukupi untuk analisa SMC/Likuidasi.",
            )

        last_close = float(p_df["close"].iloc[-1])
        atr_val = max(last_close * 0.0005, float(atr(p_df, 14).iloc[-1]))
        sweep_sc, sweep_lbl = self._detect_liquidity_sweep(p_df)
        fvg_sc, fvg_lbl = self._detect_fvg(p_df, atr_val)
        ob_sc, ob_lbl = self._detect_order_block(p_df, atr_val)

        range_df = h_df if (h_df is not None and len(h_df) >= 35) else p_df
        zone_sc, zone_pct, zone_lbl = self._dealing_range_position(range_df)

        # Psychological $1,000 round-level rejection/reclaim magnet
        psych_lvl, psych_dist_pct = nearest_psychological_level(last_close, step=1000.0)
        psych_sc = 0.0
        psych_note = f"Level Psikologis ${psych_lvl:,.0f} ({psych_dist_pct:+.2f}%)"
        last_bar = p_df.iloc[-1]
        if abs(psych_dist_pct) <= 0.35:
            if float(last_bar["low"]) < psych_lvl < float(last_bar["close"]):
                psych_sc = +0.45
                psych_note = f"Reclaim ${psych_lvl:,.0f}"
            elif float(last_bar["high"]) > psych_lvl > float(last_bar["close"]):
                psych_sc = -0.45
                psych_note = f"Rejection ${psych_lvl:,.0f}"

        score = float(
            np.clip(
                0.34 * sweep_sc + 0.22 * ob_sc + 0.20 * fvg_sc + 0.14 * zone_sc + 0.10 * psych_sc,
                -1.0,
                1.0,
            )
        )

        if sweep_sc != 0.0 and np.sign(sweep_sc) == np.sign(zone_sc):
            score = float(np.clip(score * 1.25, -1.0, 1.0))

        active_setups = [x for x in (sweep_lbl, ob_lbl, fvg_lbl) if x != "NONE"]
        strength = 0.95 if active_setups else 0.55

        if active_setups:
            summary = f"{' + '.join(active_setups[:2])} | {zone_lbl} ({zone_pct:.0f}%) | {psych_note}"
        else:
            summary = f"Belum ada Sweep/OB aktif | {zone_lbl} ({zone_pct:.0f}%) | {psych_note}"

        details: Dict[str, object] = {
            "liquidity_sweep": sweep_lbl,
            "order_block": ob_lbl,
            "fair_value_gap": fvg_lbl,
            "dealing_range_zone": zone_lbl,
            "dealing_range_pct": zone_pct,
            "psychological_level": psych_lvl,
            "psychological_dist_pct": psych_dist_pct,
            "atr_14": round(atr_val, 2),
        }
        return self.build_vote(score=score, strength=strength, summary=summary, details=details)
