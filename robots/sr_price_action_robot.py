"""Robot 9: Bitcoin Support & Resistance Price Action Sniper (Rejection vs Breakout + Volume Confirmation)."""

from __future__ import annotations

from typing import Dict, Tuple

import numpy as np
import pandas as pd

from core.indicators import atr
from core.models import MarketContext, RobotVote
from robots.base import BaseRobot


class SRPriceActionRobot(BaseRobot):
    """
    Implements classical trader Price Action around the latest established Swing Support & Resistance
    tailored specifically for Bitcoin (BTCUSD) using strictly CLOSED confirmation candles (iloc[-2])
    plus crypto volume breakout validation to filter stop-hunt fakeouts:
      1. Resistance Breakout / Retest + Bullish Close (+ Volume boost) -> BUY
      2. Resistance Rejection / Bull-Trap Fakeout + Bearish Confirmation -> SELL
      3. Support Breakdown / Retest + Bearish Close (+ Volume boost) -> SELL
      4. Support Rejection / Bear-Trap Fakeout + Bullish Confirmation -> BUY
    Also emits `ceiling_warning` / `floor_warning` so ConsensusEngine avoids chasing into unbroken S/R.
    """

    name = "sr_price_action"
    display_name = "Robot S/R Price Action"

    def _find_established_sr(self, df: pd.DataFrame) -> Tuple[float, float]:
        """Detect established Swing Support & Resistance from prior 45 bars BEFORE the last 3 candles."""
        prior = df.iloc[-48:-3] if len(df) >= 52 else df.iloc[:-3]
        highs = prior["high"].values
        lows = prior["low"].values

        swing_highs = []
        swing_lows = []
        for i in range(2, len(prior) - 2):
            h_win = highs[i - 2 : i + 3]
            l_win = lows[i - 2 : i + 3]
            if highs[i] == float(h_win.max()) and highs[i] > float(h_win.min()):
                swing_highs.append(float(highs[i]))
            if lows[i] == float(l_win.min()) and lows[i] < float(l_win.max()):
                swing_lows.append(float(lows[i]))

        resistance = max(swing_highs) if swing_highs else float(prior["high"].max())
        support = min(swing_lows) if swing_lows else float(prior["low"].min())
        return round(support, 2), round(resistance, 2)

    def _candle_metrics(self, bar: pd.Series) -> Dict[str, float]:
        o = float(bar["open"])
        h = float(bar["high"])
        l = float(bar["low"])
        c = float(bar["close"])
        full = max(h - l, 1e-6)
        body = abs(c - o)
        upper_wick = h - max(o, c)
        lower_wick = min(o, c) - l
        return {
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "full": full,
            "body": body,
            "body_ratio": body / full,
            "upper_wick": upper_wick,
            "lower_wick": lower_wick,
            "is_bull": 1.0 if c > o else 0.0,
            "is_bear": 1.0 if c < o else 0.0,
            "volume": float(bar.get("volume", 100.0)),
        }

    def analyze(self, context: MarketContext) -> RobotVote:
        p_df = context.candles.get(context.primary_tf)
        t_df = context.candles.get(context.trend_tf)
        if p_df is None or len(p_df) < 40:
            return self.build_vote(
                score=0.0,
                strength=0.2,
                available=False,
                summary="Data candle BTC belum cukup untuk analisa S/R Price Action.",
            )

        live_close = float(p_df["close"].iloc[-1])
        atr_val = max(live_close * 0.0006, float(atr(p_df, 14).iloc[-1]))
        support, resistance = self._find_established_sr(p_df)
        if t_df is not None and len(t_df) >= 40:
            t_sup, t_res = self._find_established_sr(t_df)
        else:
            t_sup, t_res = support, resistance

        # Strictly CLOSED confirmation candles (iloc[-2] = last closed, iloc[-3] = prior closed)
        prev = self._candle_metrics(p_df.iloc[-3])
        conf = self._candle_metrics(p_df.iloc[-2])

        # Bitcoin breakout volume ratio on confirmation candle vs 20-bar average
        vol_series = p_df["volume"] if "volume" in p_df.columns else pd.Series(100.0, index=p_df.index)
        vol_avg = float(vol_series.iloc[-22:-2].mean()) if len(vol_series) >= 22 else float(vol_series.mean())
        conf_vol_ratio = round(conf["volume"] / max(vol_avg, 1e-6), 2)

        zone_tol = atr_val * 0.42
        break_tol = atr_val * 0.14

        setup = "NONE"
        score = 0.0
        strength = 0.55
        ceiling_warning = False
        floor_warning = False

        # --- 1. RESISTANCE BREAKOUT / RETEST + BULLISH CLOSE -> BUY ---
        bull_breakout = (
            conf["is_bull"] > 0
            and conf["close"] > resistance + break_tol
            and conf["body_ratio"] >= 0.45
            and prev["close"] <= resistance + zone_tol
            and live_close >= resistance
        )
        bull_retest = (
            prev["close"] > resistance + break_tol
            and conf["low"] <= resistance + zone_tol
            and conf["close"] > resistance + break_tol
            and conf["is_bull"] > 0
        )

        # --- 2. RESISTANCE REJECTION / BULL-TRAP FAKEOUT + BEARISH CLOSE -> SELL ---
        touched_res = (conf["high"] >= resistance - zone_tol) or (prev["high"] >= resistance - zone_tol)
        bull_trap_fakeout = conf["high"] > resistance + break_tol and conf["close"] < resistance
        bear_engulf = (
            prev["is_bull"] > 0
            and conf["is_bear"] > 0
            and conf["close"] <= prev["open"]
            and conf["open"] >= prev["close"]
        )
        bear_pin = conf["upper_wick"] >= max(conf["body"] * 1.4, conf["full"] * 0.42) and conf["close"] < resistance
        strong_bear_reject = conf["is_bear"] > 0 and conf["body_ratio"] >= 0.45 and conf["close"] < resistance
        # Require genuine rejection reversal pattern (Fakeout / Engulfing / Pin Bar) to avoid counter-trend noise
        res_rejection = (
            touched_res
            and conf["close"] < resistance
            and live_close <= resistance + break_tol
            and (bull_trap_fakeout or bear_engulf or bear_pin)
        )

        # --- 3. SUPPORT BREAKDOWN / RETEST + BEARISH CLOSE -> SELL ---
        bear_breakdown = (
            conf["is_bear"] > 0
            and conf["close"] < support - break_tol
            and conf["body_ratio"] >= 0.45
            and prev["close"] >= support - zone_tol
            and live_close <= support
        )
        bear_retest = (
            prev["close"] < support - break_tol
            and conf["high"] >= support - zone_tol
            and conf["close"] < support - break_tol
            and conf["is_bear"] > 0
        )

        # --- 4. SUPPORT REJECTION / BEAR-TRAP FAKEOUT + BULLISH CLOSE -> BUY ---
        touched_sup = (conf["low"] <= support + zone_tol) or (prev["low"] <= support + zone_tol)
        bear_trap_fakeout = conf["low"] < support - break_tol and conf["close"] > support
        bull_engulf = (
            prev["is_bear"] > 0
            and conf["is_bull"] > 0
            and conf["close"] >= prev["open"]
            and conf["open"] <= prev["close"]
        )
        bull_pin = conf["lower_wick"] >= max(conf["body"] * 1.4, conf["full"] * 0.42) and conf["close"] > support
        strong_bull_reject = conf["is_bull"] > 0 and conf["body_ratio"] >= 0.45 and conf["close"] > support
        # Require genuine bounce reversal pattern (Bear-Trap / Engulfing / Pin Bar)
        sup_rejection = (
            touched_sup
            and conf["close"] > support
            and live_close >= support - break_tol
            and (bear_trap_fakeout or bull_engulf or bull_pin)
        )

        # Volume validation scaling specifically for Bitcoin breakouts
        vol_tag = f"Vol {conf_vol_ratio:.1f}x"
        if bull_breakout or bull_retest:
            setup = "RESISTANCE_BREAKOUT_BUY" if bull_breakout else "RESISTANCE_RETEST_BUY"
            base_sc = 0.88 if bull_breakout else 0.84
            if bull_breakout and conf_vol_ratio >= 1.25:
                score = +0.92
                strength = 1.0
                vol_tag = f"Vol Kuat {conf_vol_ratio:.1f}x"
            elif bull_breakout and conf_vol_ratio < 0.80:
                score = +0.58
                strength = 0.72
                vol_tag = f"Vol Tipis {conf_vol_ratio:.1f}x"
            else:
                score = +base_sc
                strength = 0.96
            summary = f"{setup}: Candle close tembus Resistance ${resistance:,.0f} ({vol_tag}) -> BUY"

        elif bear_breakdown or bear_retest:
            setup = "SUPPORT_BREAKDOWN_SELL" if bear_breakdown else "SUPPORT_RETEST_SELL"
            base_sc = 0.88 if bear_breakdown else 0.84
            if bear_breakdown and conf_vol_ratio >= 1.25:
                score = -0.92
                strength = 1.0
                vol_tag = f"Vol Kuat {conf_vol_ratio:.1f}x"
            elif bear_breakdown and conf_vol_ratio < 0.80:
                score = -0.58
                strength = 0.72
                vol_tag = f"Vol Tipis {conf_vol_ratio:.1f}x"
            else:
                score = -base_sc
                strength = 0.96
            summary = f"{setup}: Candle close jebol Support ${support:,.0f} ({vol_tag}) -> SELL"

        elif res_rejection:
            tag = (
                "Fakeout Bull-Trap"
                if bull_trap_fakeout
                else ("Bearish Engulfing" if bear_engulf else ("Pin Bar" if bear_pin else "Bearish Close"))
            )
            setup = "RESISTANCE_REJECTION_SELL"
            score = -0.88 if bull_trap_fakeout else -0.82
            strength = 0.96
            summary = f"Penolakan Resistance ${resistance:,.0f} ({tag}) -> konfirmasi SELL"

        elif sup_rejection:
            tag = (
                "Fakeout Bear-Trap"
                if bear_trap_fakeout
                else ("Bullish Engulfing" if bull_engulf else ("Pin Bar" if bull_pin else "Bullish Close"))
            )
            setup = "SUPPORT_REJECTION_BUY"
            score = +0.88 if bear_trap_fakeout else +0.82
            strength = 0.96
            summary = f"Pantulan Support ${support:,.0f} ({tag}) -> konfirmasi BUY"

        else:
            dist_to_res = resistance - live_close
            dist_to_sup = live_close - support
            if 0.0 <= dist_to_res <= atr_val * 0.35:
                ceiling_warning = True
                summary = f"Harga tepat di bawah Resistance ${resistance:,.0f} (tunggu breakout close / penolakan)"
            elif 0.0 <= dist_to_sup <= atr_val * 0.35:
                floor_warning = True
                summary = f"Harga tepat di atas Support ${support:,.0f} (tunggu breakdown close / pantulan)"
            else:
                summary = f"Harga di tengah area | Support ${support:,.0f} — Resistance ${resistance:,.0f}"

        details: Dict[str, object] = {
            "setup": setup,
            "support": support,
            "resistance": resistance,
            "trend_tf_support": t_sup,
            "trend_tf_resistance": t_res,
            "live_close": round(live_close, 2),
            "conf_vol_ratio": conf_vol_ratio,
            "atr_14": round(atr_val, 2),
            "ceiling_warning": ceiling_warning,
            "floor_warning": floor_warning,
        }
        return self.build_vote(score=float(np.clip(score, -1.0, 1.0)), strength=strength, summary=summary, details=details)
