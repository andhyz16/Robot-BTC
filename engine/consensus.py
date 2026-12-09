"""Master Consensus Aggregator with Smart Abstention Weighting for Bitcoin (BTCUSD)."""

from __future__ import annotations

from typing import Dict, List, Optional

import numpy as np

from config import TradingConfig
from core.indicators import adx, atr, ema, rolling_vwap
from core.models import Direction, MarketContext, RobotVote, TradeSignal
from engine.risk_manager import RiskManager

# Event/regime-driven Bitcoin robots that naturally abstain (WAIT) when no sweep/S&R trigger/funding extreme is active
EVENT_DRIVEN_ROBOTS = {
    "sr_price_action",
    "smc_liquidity",
    "derivatives",
    "crypto_macro",
    "sentiment_fng",
    "volatility_247",
}


class ConsensusEngine:
    """
    Combines votes from all 8 Bitcoin robots with:
      1. Smart Abstention Weighting: Event-driven robots abstaining in WAIT scale down
         to 0.22x so they do not drown out clear setups from Technical/VWAP + AI Ensemble.
      2. Confluence Boost / Conflict Guard: Strong directional alignment raises conviction
         into 62%-86%+; head-to-head BUY-vs-SELL conflicts stay safely in WAIT.
      3. Bitcoin Safety Veto Gates: Extreme Funding Cascade, USD FOMC/CPI Blackout,
         Flash-Crash ATR spikes, and optional Weekend block still veto auto-trade.
    """

    def __init__(self, config: TradingConfig):
        self.config = config
        self.risk_manager = RiskManager(config)

    def _extract_telemetry(self, context: MarketContext, votes: List[RobotVote]):
        funding_pct: Optional[float] = None
        if context.derivatives and context.derivatives.get("available"):
            if "funding_rate_pct" in context.derivatives:
                funding_pct = float(context.derivatives["funding_rate_pct"])

        fng_val: Optional[int] = None
        fng_label = ""
        for v in votes:
            if v.robot_name == "sentiment_fng" and v.details:
                fng = v.details.get("fear_greed")
                if isinstance(fng, dict) and "value" in fng:
                    fng_val = int(fng["value"])
                    fng_label = str(fng.get("classification", ""))
        return funding_pct, fng_val, fng_label

    def _detect_live_trend_regime(self, context: MarketContext) -> str:
        """
        Detect unmistakable active BULLISH or BEARISH trend on primary_tf + trend_tf
        so the bot refuses to repeatedly short a roaring bull rally (or buy a vertical crash).
        """
        p_df = context.candles.get(context.primary_tf)
        t_df = context.candles.get(context.trend_tf)
        if p_df is None or len(p_df) < 55:
            return "NEUTRAL"

        p_close = float(p_df["close"].iloc[-1])
        p_ema21 = float(ema(p_df["close"], 21).iloc[-1])
        p_ema50 = float(ema(p_df["close"], 50).iloc[-1])
        p_vwap = float(rolling_vwap(p_df, 48).iloc[-1])

        p_bull = (p_close > p_ema21) and (p_ema21 > p_ema50) and (p_close > p_vwap)
        p_bear = (p_close < p_ema21) and (p_ema21 < p_ema50) and (p_close < p_vwap)

        if t_df is not None and len(t_df) >= 30:
            t_close = float(t_df["close"].iloc[-1])
            t_ema9 = float(ema(t_df["close"], 9).iloc[-1])
            t_ema21 = float(ema(t_df["close"], 21).iloc[-1])
            t_bull = (t_close > t_ema21) and (t_ema9 > t_ema21)
            t_bear = (t_close < t_ema21) and (t_ema9 < t_ema21)
        else:
            t_bull, t_bear = p_bull, p_bear

        if p_bull and t_bull:
            return "STRONG_BULL"
        if p_bear and t_bear:
            return "STRONG_BEAR"
        return "NEUTRAL"

    def _extract_auditor_multipliers(self, votes: List[RobotVote]) -> Dict[str, float]:
        """
        Adaptive Self-Learning Weighting: when PerformanceAuditorRobot has >= 15 live
        evaluated signals, gently boost accurate robots (up to 1.30x) and trim lagging
        robots (down to 0.75x) using a 35% Bayesian blend.
        """
        if not getattr(self.config, "adaptive_auditor_weighting", True):
            return {}
        for v in votes:
            if v.robot_name == "performance_auditor" and v.details:
                eval_n = int(v.details.get("evaluated_signals", 0))
                per_robot = v.details.get("per_robot") or {}
                if eval_n < 15 or not isinstance(per_robot, dict):
                    return {}
                mults: Dict[str, float] = {}
                for rname, st in per_robot.items():
                    if not isinstance(st, dict) or int(st.get("total", 0)) < 5:
                        continue
                    acc = float(st.get("accuracy_pct", 50.0))
                    raw = float(np.clip(0.75 + (acc / 100.0) * 0.55, 0.75, 1.30))
                    # Gentle 35% blend toward observed accuracy so weights stay stable
                    mults[str(rname)] = round(0.65 + 0.35 * raw, 3)
                return mults
        return {}

    def aggregate(self, context: MarketContext, votes: List[RobotVote]) -> TradeSignal:
        active_votes = [v for v in votes if v.available]
        veto_reasons = [v.veto_reason for v in votes if v.veto_trade and v.veto_reason]
        funding_pct, fng_val, fng_label = self._extract_telemetry(context, votes)

        if not active_votes:
            return TradeSignal(
                signal_id=TradeSignal.new_id(),
                timestamp_utc=context.timestamp_utc.isoformat(),
                epoch_utc=int(context.timestamp_utc.timestamp()),
                symbol=context.symbol,
                timeframe=context.primary_tf,
                decision=Direction.WAIT,
                buy_confidence=0.0,
                sell_confidence=0.0,
                neutral_confidence=100.0,
                final_confidence=100.0,
                composite_score=0.0,
                auto_trade_allowed=False,
                blocked_reason="Tidak ada robot analisa Bitcoin yang aktif.",
                data_source=context.data_source,
                current_price=context.mid_price,
                spread_usd=context.spread_usd,
                risk_levels=None,
                votes=votes,
                summary_text="Semua robot analisa BTC sedang tidak tersedia.",
                funding_rate_pct=funding_pct,
                fear_greed_index=fng_val,
                fear_greed_label=fng_label,
            )

        effective_weights = {}
        auditor_mults = self._extract_auditor_multipliers(votes)
        has_any_directional = any(v.direction in (Direction.BUY, Direction.SELL) for v in active_votes)

        for v in active_votes:
            base_w = float(self.config.robot_weights.get(v.robot_name, 0.10))
            if base_w <= 0.0:
                effective_weights[v.robot_name] = 0.0
                continue
            adaptive_mult = auditor_mults.get(v.robot_name, 1.0)
            # Any event-driven robot currently in WAIT is abstaining (regardless of mild |score| 0.16..0.38)
            # so it must not flood neutral_acc and mathematically cap 3-robot setups below 70%.
            is_abstaining_event = (
                has_any_directional
                and v.robot_name in EVENT_DRIVEN_ROBOTS
                and v.direction == Direction.WAIT
            )
            effective_weights[v.robot_name] = base_w * adaptive_mult * (0.18 if is_abstaining_event else 1.0)

        w_sum = sum(effective_weights.values()) or 1.0

        buy_acc = 0.0
        sell_acc = 0.0
        neutral_acc = 0.0
        score_acc = 0.0

        for v in active_votes:
            w = effective_weights[v.robot_name] / w_sum
            buy_acc += v.buy_prob * w
            sell_acc += v.sell_prob * w
            neutral_acc += v.neutral_prob * w
            score_acc += v.score * w

        directional_votes = [
            v
            for v in active_votes
            if v.direction in (Direction.BUY, Direction.SELL) and effective_weights[v.robot_name] > 0.0
        ]
        if len(directional_votes) >= 2:
            # Weight agreement by both robot weight AND directional conviction (|score|)
            # so 1 weak dissenting vote cannot paralyze a strong 3-robot trend consensus.
            bull_votes = [v for v in directional_votes if v.direction == Direction.BUY]
            bear_votes = [v for v in directional_votes if v.direction == Direction.SELL]
            bull_power = sum(effective_weights[v.robot_name] * max(abs(v.score), 0.20) for v in bull_votes)
            bear_power = sum(effective_weights[v.robot_name] * max(abs(v.score), 0.20) for v in bear_votes)
            total_power = max(bull_power + bear_power, 1e-6)
            alignment = abs(bull_power - bear_power) / total_power

            majority_cnt = max(len(bull_votes), len(bear_votes))
            if alignment >= 0.70 or (alignment >= 0.52 and majority_cnt >= 3):
                # Scale conviction shift with number of aligned robots (3+ aligned robots reach 72%-86% cleanly)
                max_boost = 0.34 if majority_cnt >= 3 else 0.25
                neutral_cap = 0.85 if majority_cnt >= 3 else 0.75
                boost = max_boost * alignment
                shift = min(neutral_acc * neutral_cap, boost)
                if bull_power > bear_power:
                    buy_acc += shift
                else:
                    sell_acc += shift
                neutral_acc -= shift
            elif alignment < 0.30:
                penalty = 0.28 * (1.0 - alignment)
                buy_acc *= 1.0 - penalty
                sell_acc *= 1.0 - penalty
                neutral_acc = max(0.0, 1.0 - buy_acc - sell_acc)
        elif len(directional_votes) == 1:
            sole = directional_votes[0]
            if abs(sole.score) >= 0.55 and sole.confidence >= 65.0:
                shift = min(neutral_acc * 0.45, 0.14)
                if sole.direction == Direction.BUY:
                    buy_acc += shift
                else:
                    sell_acc += shift
                neutral_acc -= shift

        total_p = max(buy_acc + sell_acc + neutral_acc, 1e-9)
        buy_pct = round((buy_acc / total_p) * 100.0, 2)
        sell_pct = round((sell_acc / total_p) * 100.0, 2)
        neutral_pct = round(max(0.0, 100.0 - buy_pct - sell_pct), 2)

        min_conf = self.config.min_signal_confidence
        if buy_pct >= min_conf and buy_pct > sell_pct + 8.0:
            decision = Direction.BUY
            final_conf = buy_pct
        elif sell_pct >= min_conf and sell_pct > buy_pct + 8.0:
            decision = Direction.SELL
            final_conf = sell_pct
        else:
            decision = Direction.WAIT
            final_conf = max(neutral_pct, buy_pct, sell_pct)

        risk_levels = self.risk_manager.compute_levels(context, decision)

        blocked_reasons: List[str] = []
        if decision == Direction.WAIT:
            blocked_reasons.append(f"Keyakinan arah belum mencapai ambang minimal ({min_conf:.0f}%)")
        elif final_conf < self.config.auto_trade_min_confidence:
            blocked_reasons.append(
                f"Keyakinan {final_conf:.1f}% < batas auto-trade ({self.config.auto_trade_min_confidence:.0f}%)"
            )

        if veto_reasons:
            blocked_reasons.extend(veto_reasons)

        # Higher-Timeframe Trend Alignment Guard:
        # Block counter-trend auto-entries against a confirmed primary+trend rally/crash
        # unless an overwhelming reversal (>= 4 robots AND >= 82% confidence) is confirmed.
        trend_regime = self._detect_live_trend_regime(context)
        dir_supporters = sum(
            1 for v in active_votes if v.direction == decision and effective_weights.get(v.robot_name, 0.0) > 0.0
        )
        if decision == Direction.SELL and trend_regime == "STRONG_BULL" and not (dir_supporters >= 4 and final_conf >= 82.0):
            blocked_reasons.append(
                f"Trend Guard: Tren {context.primary_tf}/{context.trend_tf} sedang BULLISH kuat (dilarang SELL lawan arus)"
            )
        elif decision == Direction.BUY and trend_regime == "STRONG_BEAR" and not (dir_supporters >= 4 and final_conf >= 82.0):
            blocked_reasons.append(
                f"Trend Guard: Tren {context.primary_tf}/{context.trend_tf} sedang BEARISH kuat (dilarang BUY lawan arus)"
            )

        # Ceiling / Floor Guard from S/R Price Action Robot:
        # Avoid chasing BUY right under unbroken Resistance or SELL right above unbroken Support
        for v in active_votes:
            if v.robot_name == "sr_price_action" and v.details:
                if decision == Direction.BUY and v.details.get("ceiling_warning"):
                    res_lvl = v.details.get("resistance", 0)
                    blocked_reasons.append(
                        f"S/R Guard: Harga tepat di bawah Resistance ${res_lvl:,.0f} (tunggu breakout close)"
                    )
                elif decision == Direction.SELL and v.details.get("floor_warning"):
                    sup_lvl = v.details.get("support", 0)
                    blocked_reasons.append(
                        f"S/R Guard: Harga tepat di atas Support ${sup_lvl:,.0f} (tunggu breakdown close)"
                    )

        if decision in (Direction.BUY, Direction.SELL):
            # Sniper Gate 1: Minimum Quorum of Aligned Robots (default >= 2 robots agree)
            min_quorum = int(getattr(self.config, "min_sniper_robots", 2))
            if dir_supporters < min_quorum:
                blocked_reasons.append(
                    f"Sniper Quorum: Baru {dir_supporters} robot kompak {decision.value} (butuh >= {min_quorum} robot)"
                )

            # Sniper Gate 2: Zero Core Opposition (Technical & AI must not actively oppose)
            opposite_dir = Direction.SELL if decision == Direction.BUY else Direction.BUY
            for v in active_votes:
                if v.robot_name in ("technical", "neural_network") and v.direction == opposite_dir:
                    blocked_reasons.append(
                        f"Sniper Core Guard: {v.display_name} masih berlawanan ({v.direction.value})"
                    )

            # Sniper Gate 3 & 4: ADX Dead-Market Filter & Anti-Chasing Exhaustion Guard
            p_df = context.candles.get(context.primary_tf)
            if p_df is not None and len(p_df) >= 25:
                adx_now = float(adx(p_df, 14)[0].iloc[-1])
                atr_now = max(float(atr(p_df, 14).iloc[-1]), 1e-6)
                min_adx = float(getattr(self.config, "min_sniper_adx", 14.0))

                has_vol_sr_breakout = any(
                    v.robot_name == "sr_price_action"
                    and v.direction == decision
                    and v.details
                    and "BREAK" in str(v.details.get("setup", ""))
                    and float(v.details.get("conf_vol_ratio", 0.0)) >= 1.25
                    for v in active_votes
                )
                if adx_now < min_adx and not has_vol_sr_breakout:
                    blocked_reasons.append(
                        f"Sniper Sideways Filter: ADX {adx_now:.1f} < {min_adx:.0f} (pasar datar, tunggu breakout)"
                    )

                # Anti-Chasing: avoid entering right after a giant > 2.4x ATR exhaustion spike candle
                prev_bar = p_df.iloc[-2]
                prev_body = float(prev_bar["close"]) - float(prev_bar["open"])
                prev_range = float(prev_bar["high"]) - float(prev_bar["low"])
                same_dir_spike = (decision == Direction.BUY and prev_body > 0) or (
                    decision == Direction.SELL and prev_body < 0
                )
                if same_dir_spike and prev_range > 2.4 * atr_now:
                    blocked_reasons.append(
                        f"Anti-Chasing: Candle penutupan terlalu panjang ({prev_range / atr_now:.1f}x ATR), tunggu pullback"
                    )

        if decision in (Direction.BUY, Direction.SELL) and risk_levels is not None:
            if risk_levels.tp2_rr < self.config.min_risk_reward:
                blocked_reasons.append(
                    f"Risk:Reward TP2 ({risk_levels.tp2_rr:.2f}) < minimal {self.config.min_risk_reward:.2f}"
                )

        auto_trade_allowed = (
            decision in (Direction.BUY, Direction.SELL)
            and len(blocked_reasons) == 0
            and risk_levels is not None
        )
        blocked_str = " | ".join(blocked_reasons)

        supporting = [v.display_name for v in active_votes if v.direction == decision]
        mode_tag = self.config.trading_mode.upper()
        if decision == Direction.WAIT:
            summary = (
                f"[{mode_tag}] WAIT ({context.symbol} {context.primary_tf}): BUY {buy_pct:.1f}% vs SELL {sell_pct:.1f}% "
                f"(Netral {neutral_pct:.1f}%). Menunggu konfirmasi BTC lebih kuat."
            )
        else:
            status_lbl = "Siap Auto-Trade MT5" if auto_trade_allowed else f"Ditahan ({blocked_str})"
            summary = (
                f"[{mode_tag}] Sinyal {decision.value} BTC keyakinan {final_conf:.1f}% "
                f"(didukung {len(supporting)} robot). Status: {status_lbl}."
            )

        return TradeSignal(
            signal_id=TradeSignal.new_id(),
            timestamp_utc=context.timestamp_utc.isoformat(),
            epoch_utc=int(context.timestamp_utc.timestamp()),
            symbol=context.symbol,
            timeframe=context.primary_tf,
            decision=decision,
            buy_confidence=buy_pct,
            sell_confidence=sell_pct,
            neutral_confidence=neutral_pct,
            final_confidence=round(final_conf, 2),
            composite_score=round(score_acc, 4),
            auto_trade_allowed=auto_trade_allowed,
            blocked_reason=blocked_str,
            data_source=context.data_source,
            current_price=context.mid_price,
            spread_usd=context.spread_usd,
            risk_levels=risk_levels,
            votes=votes,
            summary_text=summary,
            funding_rate_pct=funding_pct,
            fear_greed_index=fng_val,
            fear_greed_label=fng_label,
        )
