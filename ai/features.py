"""Stationary multi-timeframe, VWAP, & 24/7 session/weekend feature engineering for Bitcoin AI Ensemble."""

from __future__ import annotations

from typing import List, Tuple

import numpy as np
import pandas as pd

from core.indicators import ema, enrich_dataframe, rsi

FEATURE_COLUMNS: List[str] = [
    # Multi-horizon log/pct returns (crypto scale)
    "ret_1",
    "ret_3",
    "ret_6",
    "ret_12",
    "ret_24",
    # Distance to EMA stack & Rolling VWAP normalized by ATR
    "ema9_dist",
    "ema21_dist",
    "ema50_dist",
    "ema200_dist",
    "ema_stack_slope",
    "vwap_dist",
    # Oscillators & Trend strength
    "rsi_norm",
    "macd_norm",
    "macd_hist_norm",
    "adx_norm",
    "di_diff_norm",
    "bb_pos_norm",
    "bb_width_norm",
    "atr_pct_norm",
    # Candle microstructure & crypto volume surge
    "body_ratio",
    "upper_wick_ratio",
    "lower_wick_ratio",
    "vol_ratio_log",
    # Causal Higher-Timeframe (4x horizon) & Volatility Regime
    "htf_ema_slope",
    "htf_rsi_norm",
    "atr_regime_ratio",
    # 24/7 Crypto Session & Weekend Cyclical Encoding (UTC hour + Day-of-Week)
    "session_sin",
    "session_cos",
    "dow_sin",
    "dow_cos",
]


def build_feature_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Compute 30 stationary, price-scale-invariant Bitcoin features."""
    en = enrich_dataframe(df)
    close = en["close"].replace(0.0, np.nan)
    atr_safe = en["atr_14"].replace(0.0, np.nan).bfill().fillna(1.0)

    feat = pd.DataFrame(index=en.index)
    feat["ret_1"] = en["ret_1"].clip(-0.08, 0.08) * 100.0
    feat["ret_3"] = en["ret_3"].clip(-0.12, 0.12) * 100.0
    feat["ret_6"] = en["ret_6"].clip(-0.16, 0.16) * 100.0
    feat["ret_12"] = en["ret_12"].clip(-0.22, 0.22) * 100.0
    feat["ret_24"] = en["ret_24"].clip(-0.30, 0.30) * 100.0

    feat["ema9_dist"] = ((close - en["ema_9"]) / atr_safe).clip(-6.0, 6.0)
    feat["ema21_dist"] = ((close - en["ema_21"]) / atr_safe).clip(-8.0, 8.0)
    feat["ema50_dist"] = ((close - en["ema_50"]) / atr_safe).clip(-10.0, 10.0)
    feat["ema200_dist"] = ((close - en["ema_200"]) / atr_safe).clip(-15.0, 15.0)
    feat["ema_stack_slope"] = ((en["ema_9"] - en["ema_50"]) / atr_safe).clip(-10.0, 10.0)
    feat["vwap_dist"] = ((close - en["vwap_48"]) / atr_safe).clip(-8.0, 8.0)

    feat["rsi_norm"] = (en["rsi_14"] - 50.0) / 25.0
    feat["macd_norm"] = (en["macd"] / atr_safe).clip(-5.0, 5.0)
    feat["macd_hist_norm"] = (en["macd_hist"] / atr_safe).clip(-3.0, 3.0)
    feat["adx_norm"] = (en["adx_14"] - 25.0) / 20.0
    feat["di_diff_norm"] = ((en["plus_di"] - en["minus_di"]) / 40.0).clip(-2.5, 2.5)
    feat["bb_pos_norm"] = (en["bb_pos"] - 0.5) * 2.0
    feat["bb_width_norm"] = (en["bb_width"] * 50.0).clip(0.0, 12.0)
    feat["atr_pct_norm"] = (en["atr_pct"] * 500.0).clip(0.0, 25.0)

    feat["body_ratio"] = en["body_ratio"].clip(-1.0, 1.0)
    feat["upper_wick_ratio"] = en["upper_wick_ratio"].clip(0.0, 1.0)
    feat["lower_wick_ratio"] = en["lower_wick_ratio"].clip(0.0, 1.0)
    feat["vol_ratio_log"] = np.log1p(en["vol_ratio"].clip(0.0, 12.0))

    ema_36 = ema(close, 36)
    ema_120 = ema(close, 120)
    feat["htf_ema_slope"] = ((ema_36 - ema_120) / atr_safe).clip(-15.0, 15.0)
    feat["htf_rsi_norm"] = (rsi(close, 56) - 50.0) / 25.0
    atr_ma50 = en["atr_14"].rolling(50, min_periods=1).mean().replace(0.0, np.nan).bfill().fillna(1.0)
    feat["atr_regime_ratio"] = (en["atr_14"] / atr_ma50).clip(0.2, 4.5) - 1.0

    # 24/7 UTC hour + Day-of-Week encoding (captures US ETF hours & Weekend liquidity shifts)
    if isinstance(en.index, pd.DatetimeIndex):
        hours = en.index.hour + (en.index.minute / 60.0)
        dow = en.index.day_of_week + (hours / 24.0)
    else:
        hours = np.zeros(len(en))
        dow = np.zeros(len(en))
    h_rad = 2.0 * np.pi * (np.asarray(hours, dtype=np.float32) / 24.0)
    d_rad = 2.0 * np.pi * (np.asarray(dow, dtype=np.float32) / 7.0)
    feat["session_sin"] = np.sin(h_rad)
    feat["session_cos"] = np.cos(h_rad)
    feat["dow_sin"] = np.sin(d_rad)
    feat["dow_cos"] = np.cos(d_rad)

    return feat[FEATURE_COLUMNS].replace([np.inf, -np.inf], 0.0).fillna(0.0)


def build_gbdt_features_from_sequences(x_seq: np.ndarray, x_tab: np.ndarray) -> np.ndarray:
    """Summarize rolling sequence windows into rich tabular vectors for HistGradientBoosting (6 * F)."""
    recent = x_seq[:, -6:, :]
    recent_mean = recent.mean(axis=1)
    recent_slope = x_seq[:, -1, :] - x_seq[:, -6, :]
    full_mean = x_seq.mean(axis=1)
    full_std = x_seq.std(axis=1)
    delta_mean = x_tab - full_mean
    return np.concatenate(
        [x_tab, recent_mean, recent_slope, full_mean, full_std, delta_mean],
        axis=1,
    ).astype(np.float32)


def create_triple_barrier_labels(
    df: pd.DataFrame,
    horizon: int = 16,
    tp_atr_mult: float = 1.45,
    sl_atr_mult: float = 1.00,
) -> np.ndarray:
    """
    Create tradeable 3-class Bitcoin labels using Triple-Barrier ATR logic:
      0 = SELL (price hits -tp_atr_mult*ATR before +sl_atr_mult*ATR)
      1 = NEUTRAL (sideways / choppy)
      2 = BUY  (price hits +tp_atr_mult*ATR before -sl_atr_mult*ATR)
    """
    en = enrich_dataframe(df)
    closes = en["close"].values
    highs = en["high"].values
    lows = en["low"].values
    atrs = en["atr_14"].values
    n = len(df)
    labels = np.ones(n, dtype=np.int64)

    for i in range(n - horizon):
        entry = closes[i]
        a = max(atrs[i], entry * 0.0008)
        up_tp = entry + tp_atr_mult * a
        up_sl = entry - sl_atr_mult * a
        dn_tp = entry - tp_atr_mult * a
        dn_sl = entry + sl_atr_mult * a

        buy_hit = False
        sell_hit = False
        for j in range(i + 1, i + 1 + horizon):
            if not buy_hit and lows[j] <= up_sl:
                up_tp = float("inf")
            elif highs[j] >= up_tp:
                buy_hit = True
                break

            if not sell_hit and highs[j] >= dn_sl:
                dn_tp = -float("inf")
            elif lows[j] <= dn_tp:
                sell_hit = True
                break

        if buy_hit and not sell_hit:
            labels[i] = 2
        elif sell_hit and not buy_hit:
            labels[i] = 0
        else:
            net_move = (closes[i + horizon] - entry) / a
            if net_move >= tp_atr_mult * 0.85:
                labels[i] = 2
            elif net_move <= -tp_atr_mult * 0.85:
                labels[i] = 0
            else:
                labels[i] = 1

    return labels


def build_sequences(
    feature_matrix: np.ndarray,
    labels: np.ndarray | None,
    seq_len: int = 32,
    horizon: int = 16,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray | None]:
    """Slice feature matrix into rolling (N, seq_len, F) sequences and latest-bar (N, F) vectors."""
    n = len(feature_matrix)
    end_idx = n - horizon if labels is not None else n
    if end_idx <= seq_len:
        raise ValueError(f"Not enough bars ({n}) to build sequences of length {seq_len}.")

    x_seq = []
    x_tab = []
    y_out = [] if labels is not None else None

    for i in range(seq_len - 1, end_idx):
        x_seq.append(feature_matrix[i - seq_len + 1 : i + 1])
        x_tab.append(feature_matrix[i])
        if labels is not None and y_out is not None:
            y_out.append(labels[i])

    x_seq_arr = np.asarray(x_seq, dtype=np.float32)
    x_tab_arr = np.asarray(x_tab, dtype=np.float32)
    y_arr = np.asarray(y_out, dtype=np.int64) if y_out is not None else None
    return x_seq_arr, x_tab_arr, y_arr
