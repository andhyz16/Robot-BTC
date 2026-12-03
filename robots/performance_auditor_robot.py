"""Robot 8: Walk-Forward Performance Auditor & Adaptive Coach for Bitcoin Multi-Robot System."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import sqlite3
from typing import Any, Dict, List

import numpy as np

from core.models import MarketContext, RobotVote
from robots.base import BaseRobot


class PerformanceAuditorRobot(BaseRobot):
    """
    Audits recent historical Bitcoin robot votes stored in SQLite against actual subsequent
    BTCUSD price movement (>= 0.08% materiality move), providing:
      - Per-robot walk-forward directional hit-rate
      - Recommended adaptive weight adjustments
      - Team consensus accuracy tracking
    """

    name = "performance_auditor"
    display_name = "Robot Auditor Performa"

    def _lookup_outcome_price(
        self,
        candles: Any,
        signal_ts: datetime,
        horizon_minutes: int,
        fallback_price: float,
    ) -> float:
        """Look up actual BTC close price at signal_ts + horizon_minutes from historical candles."""
        if candles is None or getattr(candles, "empty", True):
            return fallback_price
        try:
            import pandas as pd

            target_ts = pd.Timestamp(signal_ts + timedelta(minutes=horizon_minutes))
            idx = candles.index
            if idx.tz is None:
                target_ts = target_ts.tz_localize(None)
            else:
                target_ts = target_ts.tz_convert(idx.tz)
            pos = int(idx.searchsorted(target_ts, side="left"))
            if 0 <= pos < len(candles):
                return float(candles["close"].iloc[pos])
        except Exception:
            pass
        return fallback_price

    def _evaluate_recent_signals(self, context: MarketContext) -> Dict[str, Any]:
        db_path = self.config.database_path
        if not db_path.exists():
            return {"evaluated_signals": 0, "per_robot": {}, "recommended_weights": {}}

        try:
            with sqlite3.connect(db_path) as conn:
                rows = conn.execute(
                    "SELECT timestamp_utc, current_price, payload_json FROM signals "
                    "ORDER BY timestamp_utc DESC LIMIT 120"
                ).fetchall()
        except Exception:
            return {"evaluated_signals": 0, "per_robot": {}, "recommended_weights": {}}

        now_utc = context.timestamp_utc
        current_price = context.mid_price
        eval_candles = context.candles.get(context.primary_tf)
        horizon_min = 30 if self.config.trading_mode == "scalping" else 60

        robot_stats: Dict[str, Dict[str, int]] = {}
        evaluated_count = 0
        recent_consensus_hits = 0
        recent_consensus_total = 0

        for ts_str, old_price, payload_json in rows:
            try:
                ts = datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                age_min = (now_utc - ts).total_seconds() / 60.0
                if age_min < float(horizon_min) or age_min > 1440.0:
                    continue

                old_p = float(old_price)
                if old_p <= 0:
                    continue
                outcome_price = self._lookup_outcome_price(
                    eval_candles, ts, horizon_minutes=horizon_min, fallback_price=current_price
                )
                pct_move = ((outcome_price - old_p) / old_p) * 100.0
                # Bitcoin materiality floor: at least 0.10% move at horizon
                if abs(pct_move) < 0.10:
                    continue

                actual_dir = "BUY" if pct_move > 0 else "SELL"
                payload = json.loads(payload_json)
                evaluated_count += 1

                dec = payload.get("decision", "WAIT")
                if dec in ("BUY", "SELL"):
                    recent_consensus_total += 1
                    if dec == actual_dir:
                        recent_consensus_hits += 1

                for v in payload.get("votes", []):
                    rname = str(v.get("robot_name", ""))
                    if not rname or rname == self.name or not v.get("available", True):
                        continue
                    vdir = str(v.get("direction", "WAIT"))
                    if vdir not in ("BUY", "SELL"):
                        continue
                    st = robot_stats.setdefault(rname, {"hits": 0, "total": 0})
                    st["total"] += 1
                    if vdir == actual_dir:
                        st["hits"] += 1
            except Exception:
                continue

        per_robot: Dict[str, Dict[str, Any]] = {}
        raw_rec: Dict[str, float] = {}
        for rname, st in robot_stats.items():
            acc = round((st["hits"] / max(st["total"], 1)) * 100.0, 1)
            per_robot[rname] = {
                "hits": st["hits"],
                "total": st["total"],
                "accuracy_pct": acc,
            }
            base_w = float(self.config.robot_weights.get(rname, 0.10))
            if base_w <= 0.0:
                continue
            factor = float(np.clip(0.65 + (acc / 100.0) * 0.70, 0.65, 1.35))
            raw_rec[rname] = base_w * factor

        rec_sum = sum(raw_rec.values()) or 1.0
        recommended_weights = {k: round(v / rec_sum, 3) for k, v in raw_rec.items()}
        consensus_acc = (
            round((recent_consensus_hits / recent_consensus_total) * 100.0, 1)
            if recent_consensus_total > 0
            else None
        )

        return {
            "evaluated_signals": evaluated_count,
            "consensus_evaluated": recent_consensus_total,
            "consensus_accuracy_pct": consensus_acc,
            "per_robot": per_robot,
            "recommended_weights": recommended_weights,
        }

    def analyze(self, context: MarketContext) -> RobotVote:
        audit = self._evaluate_recent_signals(context)
        eval_n = int(audit["evaluated_signals"])
        per_robot: Dict[str, Dict[str, Any]] = audit["per_robot"]

        if eval_n < 3 or not per_robot:
            return self.build_vote(
                score=0.0,
                strength=0.35,
                available=True,
                summary=f"Mengumpulkan riwayat audit BTC ({eval_n} sampel >=30m); siap evaluasi otomatis.",
                details=audit,
            )

        ranked: List[tuple] = sorted(
            per_robot.items(),
            key=lambda kv: (kv[1]["accuracy_pct"], kv[1]["total"]),
            reverse=True,
        )
        top_name, top_stat = ranked[0]
        avg_acc = float(np.mean([st["accuracy_pct"] for _, st in ranked]))

        summary = (
            f"Audit {eval_n} sinyal BTC: rata-rata tim {avg_acc:.0f}% | "
            f"Terbaik: {top_name} ({top_stat['accuracy_pct']:.0f}%, n={top_stat['total']})"
        )
        return self.build_vote(
            score=0.0,
            strength=0.45,
            available=True,
            summary=summary,
            details=audit,
        )
