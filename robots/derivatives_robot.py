"""Robot 4: Bitcoin Perpetual Futures Derivatives Robot (Funding Rate, Open Interest, L/S & Taker Flow)."""

from __future__ import annotations

from typing import Any, Dict

import numpy as np

from core.models import MarketContext, RobotVote
from robots.base import BaseRobot


class DerivativesRobot(BaseRobot):
    """
    Bitcoin-specific alpha robot reading Perpetual Futures telemetry:
      1. Funding Rate (8h %):
         - Extreme positive (> +0.05%) = crowded longs -> contrarian bearish flush risk
         - Negative (< -0.01%) = crowded shorts -> short-squeeze bullish fuel
         - Healthy mild positive (+0.005% .. +0.03%) = normal bull demand
      2. Price + Open Interest (OI) 4h Regime Matrix:
         - Price Up + OI Up = Strong bullish trend continuation
         - Price Down + OI Up = Strong bearish trend continuation
         - Price Up + OI Down = Short-covering rally (milder)
         - Price Down + OI Down = Long liquidation flush (exhaustion)
      3. Taker Buy/Sell Volume Ratio (aggressive market order flow)
      4. Global Long/Short Retail Account Ratio (mild contrarian at extremes)
      5. Mark vs Index Basis Premium
    """

    name = "derivatives"
    display_name = "Robot Derivatif (Funding/OI)"

    def analyze(self, context: MarketContext) -> RobotVote:
        deriv: Dict[str, Any] = context.derivatives or {}
        if not deriv.get("available"):
            return self.build_vote(
                score=0.0,
                strength=0.25,
                available=False,
                summary="Data derivatif Binance Futures (Funding/OI) tidak tersedia.",
                details={"available": False},
            )

        funding = float(deriv.get("funding_rate_pct", 0.0))
        oi_chg = float(deriv.get("oi_change_4h_pct", 0.0))
        ls_ratio = float(deriv.get("long_short_ratio", 1.0))
        taker_ratio = float(deriv.get("taker_buy_sell_ratio", 1.0))
        basis_pct = float(deriv.get("basis_pct", 0.0))

        # Recent 4h BTC price change from primary candles
        p_df = context.candles.get(context.primary_tf)
        price_chg_pct = 0.0
        if p_df is not None and len(p_df) >= 16:
            price_chg_pct = (
                (float(p_df["close"].iloc[-1]) / float(p_df["close"].iloc[-16])) - 1.0
            ) * 100.0

        # 1. Funding Rate Score (-1 .. +1)
        if funding >= 0.06:
            funding_score = -0.85
            funding_tag = "OVERHEATED_LONGS"
        elif funding >= 0.035:
            funding_score = -0.35
            funding_tag = "ELEVATED_FUNDING"
        elif funding <= -0.025:
            funding_score = +0.85
            funding_tag = "SHORT_SQUEEZE_ZONE"
        elif funding < 0.0:
            funding_score = +0.40
            funding_tag = "NEGATIVE_FUNDING"
        else:
            funding_score = +0.18
            funding_tag = "HEALTHY_FUNDING"

        # 2. Price + Open Interest Regime Matrix (-1 .. +1)
        if price_chg_pct > 0.25 and oi_chg > 0.8:
            oi_score = +0.80
            oi_regime = "NEW_LONGS_TREND"
        elif price_chg_pct < -0.25 and oi_chg > 0.8:
            oi_score = -0.80
            oi_regime = "NEW_SHORTS_TREND"
        elif price_chg_pct > 0.25 and oi_chg < -0.8:
            oi_score = +0.20
            oi_regime = "SHORT_COVERING"
        elif price_chg_pct < -0.25 and oi_chg < -0.8:
            oi_score = +0.15  # Deleveraging flush often nears local bottom
            oi_regime = "LONG_LIQUIDATION_FLUSH"
        else:
            oi_score = 0.0
            oi_regime = "NEUTRAL_OI"

        # 3. Aggressive Taker Buy/Sell Flow (-1 .. +1)
        taker_score = float(np.clip((taker_ratio - 1.0) * 3.5, -1.0, 1.0))

        # 4. Retail Long/Short Ratio (mild contrarian when >1.8 or <0.7)
        if ls_ratio > 1.85:
            ls_score = -0.55
        elif ls_ratio > 1.45:
            ls_score = -0.20
        elif ls_ratio < 0.68:
            ls_score = +0.55
        elif ls_ratio < 0.85:
            ls_score = +0.20
        else:
            ls_score = 0.0

        # 5. Perpetual Basis Premium (-1 .. +1)
        if abs(basis_pct) > 0.25:
            basis_score = -0.35 if basis_pct > 0 else +0.35  # Over-leveraged premium/discount
        else:
            basis_score = float(np.clip(basis_pct * 4.0, -0.4, 0.4))

        score = float(
            np.clip(
                0.30 * funding_score
                + 0.28 * oi_score
                + 0.22 * taker_score
                + 0.12 * ls_score
                + 0.08 * basis_score,
                -1.0,
                1.0,
            )
        )

        # Safety Veto if funding rate is extraordinarily extreme (imminent liquidation cascade)
        veto = False
        veto_reason = ""
        veto_limit = float(getattr(self.config, "extreme_funding_veto_pct", 0.10))
        if abs(funding) >= veto_limit:
            veto = True
            veto_reason = f"Funding Rate Ekstrem ({funding:+.4f}%): risiko liquidation cascade tinggi"

        summary = (
            f"Funding {funding:+.4f}% ({funding_tag}) | OI 4h {oi_chg:+.1f}% ({oi_regime}) | "
            f"Taker {taker_ratio:.2f} | L/S {ls_ratio:.2f}"
        )
        details = {
            **deriv,
            "funding_tag": funding_tag,
            "oi_regime": oi_regime,
            "price_chg_ref_pct": round(price_chg_pct, 2),
            "component_scores": {
                "funding": round(funding_score, 3),
                "oi_matrix": round(oi_score, 3),
                "taker_flow": round(taker_score, 3),
                "long_short_contrarian": round(ls_score, 3),
                "basis": round(basis_score, 3),
            },
        }
        return self.build_vote(
            score=score,
            strength=0.90,
            available=True,
            veto_trade=veto,
            veto_reason=veto_reason,
            summary=summary,
            details=details,
        )
