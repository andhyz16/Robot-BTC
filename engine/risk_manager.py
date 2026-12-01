"""Dynamic Entry, Stop Loss, Multi-Target TP & Volatility Position-Scaling Engine for BTCUSD."""

from __future__ import annotations

from typing import Optional

from config import TradingConfig
from core.indicators import atr, detect_swing_levels
from core.models import Direction, MarketContext, RiskLevels


class RiskManager:
    """Computes percentage- and ATR-scaled SL, TP1/TP2/TP3, and crypto risk scaling for Bitcoin."""

    def __init__(self, config: TradingConfig):
        self.config = config

    def compute_levels(self, context: MarketContext, direction: Direction) -> Optional[RiskLevels]:
        primary_df = context.candles.get(context.primary_tf)
        trend_df = context.candles.get(context.trend_tf)
        if primary_df is None or len(primary_df) < 25:
            return None

        ref_price = max(context.mid_price, float(primary_df["close"].iloc[-1]), 1.0)
        atr_series = atr(primary_df, 14)
        atr_primary = float(atr_series.iloc[-1])
        atr_avg = float(atr_series.tail(50).mean())
        atr_ratio = atr_primary / max(atr_avg, 1e-6)
        atr_trend = (
            float(atr(trend_df, 14).iloc[-1])
            if (trend_df is not None and len(trend_df) >= 20)
            else atr_primary * 1.45
        )

        # Price-relative ATR blending & stop bounds (adapts automatically whether BTC is $40k or $150k)
        mode = self.config.trading_mode
        if mode == "scalping":
            blended_atr = max(ref_price * 0.0012, 0.78 * atr_primary + 0.22 * (atr_trend * 0.55))
            min_sl = max(ref_price * 0.0018, blended_atr * 0.90)
            max_sl = max(ref_price * 0.0120, blended_atr * 2.25)
        elif mode == "swing":
            blended_atr = max(ref_price * 0.0035, 0.65 * atr_primary + 0.35 * (atr_trend * 0.60))
            min_sl = max(ref_price * 0.0060, blended_atr * 1.15)
            max_sl = max(ref_price * 0.0450, blended_atr * 3.00)
        else:
            blended_atr = max(ref_price * 0.0020, 0.70 * atr_primary + 0.30 * (atr_trend * 0.55))
            min_sl = max(ref_price * 0.0030, blended_atr * 1.00)
            max_sl = max(ref_price * 0.0240, blended_atr * 2.60)

        # Dynamic lot/risk scaling recommendation for volatile crypto conditions
        is_weekend = context.timestamp_utc.weekday() >= 5
        risk_scale = 1.0
        if atr_ratio > 1.7:
            risk_scale *= 0.65
        elif atr_ratio > 1.35:
            risk_scale *= 0.80
        if is_weekend:
            risk_scale *= 0.75
        risk_scale = round(max(0.40, min(1.0, risk_scale)), 2)

        support, resistance = detect_swing_levels(primary_df, lookback=45)
        base_sl_dist = blended_atr * self.config.atr_sl_multiplier

        if direction == Direction.BUY:
            entry = round(context.ask, 2)
            struct_dist = (entry - support) + (0.28 * blended_atr)
            if min_sl <= struct_dist <= max_sl:
                sl_dist = struct_dist
                notes = "SL mengikuti struktur Swing Low BTC + buffer ATR"
            else:
                sl_dist = max(min_sl, min(max_sl, base_sl_dist))
                notes = f"SL berbasis ATR BTC ({mode}) dinamis"

            stop_loss = round(entry - sl_dist, 2)
            tp1 = round(entry + sl_dist * self.config.tp1_rr, 2)
            tp2 = round(entry + sl_dist * self.config.tp2_rr, 2)
            tp3 = round(entry + sl_dist * self.config.tp3_rr, 2)

            if resistance > entry + sl_dist * 0.9 and tp1 > resistance and (tp1 - resistance) < 0.4 * blended_atr:
                tp1 = round(resistance - 0.15 * blended_atr, 2)

        elif direction == Direction.SELL:
            entry = round(context.bid, 2)
            struct_dist = (resistance - entry) + (0.28 * blended_atr)
            if min_sl <= struct_dist <= max_sl:
                sl_dist = struct_dist
                notes = "SL mengikuti struktur Swing High BTC + buffer ATR"
            else:
                sl_dist = max(min_sl, min(max_sl, base_sl_dist))
                notes = f"SL berbasis ATR BTC ({mode}) dinamis"

            stop_loss = round(entry + sl_dist, 2)
            tp1 = round(entry - sl_dist * self.config.tp1_rr, 2)
            tp2 = round(entry - sl_dist * self.config.tp2_rr, 2)
            tp3 = round(entry - sl_dist * self.config.tp3_rr, 2)

            if support < entry - sl_dist * 0.9 and tp1 < support and (support - tp1) < 0.4 * blended_atr:
                tp1 = round(support + 0.15 * blended_atr, 2)

        else:
            entry = round(context.mid_price, 2)
            sl_dist = round(max(min_sl, min(max_sl, base_sl_dist)), 2)
            return RiskLevels(
                entry=entry,
                stop_loss=0.0,
                tp1=0.0,
                tp2=0.0,
                tp3=0.0,
                sl_distance=sl_dist,
                sl_pct=round((sl_dist / max(entry, 1.0)) * 100.0, 2),
                tp1_rr=self.config.tp1_rr,
                tp2_rr=self.config.tp2_rr,
                tp3_rr=self.config.tp3_rr,
                atr_value=round(blended_atr, 2),
                support_level=support,
                resistance_level=resistance,
                suggested_risk_scale=risk_scale,
                notes="Mode WAIT - menunggu konfirmasi keyakinan BTC lebih kuat",
            )

        actual_tp1_rr = round(abs(tp1 - entry) / max(sl_dist, 1e-6), 2)
        actual_tp2_rr = round(abs(tp2 - entry) / max(sl_dist, 1e-6), 2)
        actual_tp3_rr = round(abs(tp3 - entry) / max(sl_dist, 1e-6), 2)
        sl_pct = round((sl_dist / max(entry, 1.0)) * 100.0, 2)

        if risk_scale < 0.95:
            notes += f" | Saran skala lot {int(risk_scale * 100)}% (volatilitas/weekend)"

        return RiskLevels(
            entry=entry,
            stop_loss=stop_loss,
            tp1=tp1,
            tp2=tp2,
            tp3=tp3,
            sl_distance=round(sl_dist, 2),
            sl_pct=sl_pct,
            tp1_rr=actual_tp1_rr,
            tp2_rr=actual_tp2_rr,
            tp3_rr=actual_tp3_rr,
            atr_value=round(blended_atr, 2),
            support_level=support,
            resistance_level=resistance,
            suggested_risk_scale=risk_scale,
            notes=notes,
        )
