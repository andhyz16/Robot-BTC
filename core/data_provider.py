"""Hybrid Bitcoin Market Data Provider: MT5 local -> Binance Public 24/7 -> yfinance -> synthetic fallback."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests

from config import TradingConfig
from core.models import MarketContext

logger = logging.getLogger(__name__)

# Cross-market assets correlated with Bitcoin (BTCUSD)
CRYPTO_INTERMARKET_TICKERS = {
    "ETH": "ETH-USD",     # Ethereum (crypto market breadth, positive correlation)
    "NDX": "^IXIC",       # NASDAQ Composite (US tech liquidity, positive correlation)
    "DXY": "DX-Y.NYB",    # US Dollar Index (negative correlation with BTC)
    "VIX": "^VIX",        # Equity Fear Index (short-term negative / risk-off for BTC)
    "GOLD": "GC=F",       # Gold Futures (macro store-of-value reference)
}

BINANCE_TF_MAP = {
    "M5": "5m",
    "M15": "15m",
    "M30": "30m",
    "H1": "1h",
    "H4": "4h",
    "D1": "1d",
}

YFINANCE_TF_MAP = {
    "M5": ("5m", "10d"),
    "M15": ("15m", "30d"),
    "M30": ("30m", "60d"),
    "H1": ("60m", "90d"),
    "H4": ("60m", "180d"),
    "D1": ("1d", "2y"),
}


def _standardize_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize DataFrame columns to ['open', 'high', 'low', 'close', 'volume'] with UTC DatetimeIndex."""
    if df is None or df.empty:
        return pd.DataFrame()

    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = [c[0] for c in out.columns]
    out.columns = [str(c).strip().lower() for c in out.columns]

    if "volume" not in out.columns:
        if "tick_volume" in out.columns:
            out["volume"] = out["tick_volume"]
        elif "real_volume" in out.columns:
            out["volume"] = out["real_volume"]
        else:
            out["volume"] = 100.0

    out = out.loc[:, ~out.columns.duplicated(keep="first")]

    if "time" in out.columns:
        out["time"] = pd.to_datetime(out["time"], unit="s", utc=True, errors="coerce")
        out = out.set_index("time")
    elif not isinstance(out.index, pd.DatetimeIndex):
        out.index = pd.to_datetime(out.index, utc=True, errors="coerce")
    elif out.index.tz is None:
        out.index = out.index.tz_localize("UTC")
    else:
        out.index = out.index.tz_convert("UTC")

    for col in ("open", "high", "low", "close"):
        if col not in out.columns:
            return pd.DataFrame()
    if "volume" not in out.columns:
        out["volume"] = 100.0

    out = out[["open", "high", "low", "close", "volume"]].astype(float)
    out = out.dropna().sort_index()
    out = out[~out.index.duplicated(keep="last")]
    return out


def generate_synthetic_btc_ohlcv(
    bars: int = 500,
    timeframe: str = "M15",
    seed: int = 42,
    base_price: float = 92500.0,
) -> pd.DataFrame:
    """Generate realistic 24/7 synthetic BTCUSD candles with crypto-scale volatility & wicks."""
    rng = np.random.default_rng(seed)
    minutes_map = {"M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240, "D1": 1440}
    step_min = minutes_map.get(timeframe.upper(), 15)

    end = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    idx = [end - timedelta(minutes=step_min * (bars - 1 - i)) for i in range(bars)]

    t = np.linspace(0, 8 * np.pi, bars)
    regime_drift = 0.00032 * np.sin(t * 0.38) + 0.00014 * np.cos(t * 0.17)
    # Bitcoin volatility ~2.4x higher than Gold
    vol_scale = 0.0026 * np.sqrt(step_min / 15.0)
    shocks = rng.normal(loc=0.0, scale=vol_scale, size=bars)
    # Occasional volatility burst (crypto impulse / stop-hunt)
    burst_mask = rng.random(bars) < 0.04
    shocks = shocks + burst_mask * rng.normal(0.0, vol_scale * 2.1, size=bars)
    log_rets = regime_drift + shocks

    closes = base_price * np.exp(np.cumsum(log_rets))
    opens = np.roll(closes, 1)
    opens[0] = base_price

    up_wick = np.abs(rng.normal(0.0, vol_scale * 0.95, size=bars)) * closes
    dn_wick = np.abs(rng.normal(0.0, vol_scale * 0.95, size=bars)) * closes
    highs = np.maximum(opens, closes) + up_wick
    lows = np.minimum(opens, closes) - dn_wick
    base_vol = rng.lognormal(mean=5.8, sigma=0.65, size=bars)
    volumes = np.round(base_vol * (1.0 + 1.8 * burst_mask), 2)

    return pd.DataFrame(
        {
            "open": np.round(opens, 2),
            "high": np.round(highs, 2),
            "low": np.round(lows, 2),
            "close": np.round(closes, 2),
            "volume": volumes,
        },
        index=pd.DatetimeIndex(idx, tz="UTC"),
    )


def generate_synthetic_derivatives(seed: int = 42) -> Dict[str, Any]:
    """Realistic synthetic Binance Futures derivatives snapshot for offline mode."""
    rng = np.random.default_rng(seed)
    funding = float(np.round(rng.uniform(-0.015, 0.035), 4))
    oi_change_4h = float(np.round(rng.uniform(-3.0, 4.5), 2))
    ls_ratio = float(np.round(rng.uniform(0.85, 1.45), 3))
    taker_ratio = float(np.round(rng.uniform(0.88, 1.18), 3))
    basis_pct = float(np.round(rng.uniform(-0.04, 0.09), 4))
    return {
        "available": True,
        "source": "synthetic_demo",
        "funding_rate_pct": funding,
        "mark_price": 92510.0,
        "index_price": 92495.0,
        "basis_pct": basis_pct,
        "open_interest_btc": 84500.0,
        "oi_change_4h_pct": oi_change_4h,
        "long_short_ratio": ls_ratio,
        "taker_buy_sell_ratio": taker_ratio,
    }


class MarketDataProvider:
    """Unified Bitcoin data provider supporting MT5, Binance Public 24/7, yfinance, and synthetic fallback."""

    def __init__(self, config: TradingConfig):
        self.config = config
        self._mt5_module = None
        self._mt5_connected = False
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": "BitcoinAI-TradingBot/1.0"})

    # ------------------------------------------------------------------
    # MetaTrader 5 Local Connection
    # ------------------------------------------------------------------
    def _try_connect_mt5(self) -> bool:
        if not self.config.mt5_enabled:
            return False
        try:
            import MetaTrader5 as mt5  # type: ignore
        except ImportError:
            logger.debug("MetaTrader5 Python package not installed; falling back to public crypto feeds.")
            return False

        self._mt5_module = mt5
        init_kwargs: Dict[str, Any] = {}
        if self.config.mt5_terminal_path:
            init_kwargs["path"] = self.config.mt5_terminal_path
        if self.config.mt5_login and self.config.mt5_password and self.config.mt5_server:
            try:
                init_kwargs["login"] = int(self.config.mt5_login)
                init_kwargs["password"] = self.config.mt5_password
                init_kwargs["server"] = self.config.mt5_server
            except ValueError:
                logger.warning("MT5_LOGIN is not an integer; using default active terminal session.")

        if not mt5.initialize(**init_kwargs):
            logger.warning("MT5 initialize failed: %s", mt5.last_error())
            self._mt5_connected = False
            return False

        self._mt5_connected = True
        return True

    def _resolve_mt5_symbol(self, mt5) -> Optional[str]:
        candidates = [self.config.symbol] + [
            s for s in self.config.mt5_symbol_aliases if s != self.config.symbol
        ]
        for sym in candidates:
            info = mt5.symbol_info(sym)
            if info is not None:
                if not info.visible:
                    mt5.symbol_select(sym, True)
                return sym

        # Auto-discover broker-specific Bitcoin symbols (e.g., BTCUSD.vx, BTCUSDm, BITCOIN, BTCUSDT.a)
        for pattern in ("*BTCUSD*", "*BTC*USD*", "*BITCOIN*"):
            try:
                matched = mt5.symbols_get(pattern)
            except Exception:
                matched = None
            if not matched:
                continue
            ordered = sorted(
                matched,
                key=lambda item: (0 if getattr(item, "visible", False) else 1, len(item.name), item.name),
            )
            chosen = ordered[0].name
            mt5.symbol_select(chosen, True)
            logger.info("Auto-discovered MT5 Bitcoin symbol: %s", chosen)
            return chosen
        return None

    def _mt5_timeframe(self, mt5, tf: str):
        mapping = {
            "M5": mt5.TIMEFRAME_M5,
            "M15": mt5.TIMEFRAME_M15,
            "M30": mt5.TIMEFRAME_M30,
            "H1": mt5.TIMEFRAME_H1,
            "H4": mt5.TIMEFRAME_H4,
            "D1": mt5.TIMEFRAME_D1,
        }
        return mapping.get(tf.upper(), mt5.TIMEFRAME_M15)

    def _fetch_mt5_btc(
        self, timeframes: Tuple[str, ...], bars: int = 400
    ) -> Optional[Tuple[str, Dict[str, pd.DataFrame], float, float, float]]:
        if not self._try_connect_mt5():
            return None
        mt5 = self._mt5_module
        resolved = self._resolve_mt5_symbol(mt5)
        if not resolved:
            logger.warning("No matching Bitcoin symbol found in MT5 Market Watch.")
            return None

        candles: Dict[str, pd.DataFrame] = {}
        for tf in timeframes:
            rates = mt5.copy_rates_from_pos(resolved, self._mt5_timeframe(mt5, tf), 0, bars)
            if rates is None or len(rates) < 50:
                logger.warning("MT5 returned insufficient bars for %s %s", resolved, tf)
                return None
            candles[tf] = _standardize_ohlcv(pd.DataFrame(rates))

        tick = mt5.symbol_info_tick(resolved)
        if tick is not None and tick.bid > 0 and tick.ask > 0:
            bid = float(tick.bid)
            ask = float(tick.ask)
            spread_usd = round(max(0.0, ask - bid), 2)
        else:
            last_close = float(candles[timeframes[0]]["close"].iloc[-1])
            bid, ask, spread_usd = round(last_close, 2), round(last_close + 15.0, 2), 15.0

        return resolved, candles, bid, ask, spread_usd

    # ------------------------------------------------------------------
    # Binance Public Spot & Futures REST API (Free, 24/7, No API Key)
    # ------------------------------------------------------------------
    def _fetch_binance_klines(self, symbol: str, timeframe: str, bars: int = 400) -> pd.DataFrame:
        interval = BINANCE_TF_MAP.get(timeframe.upper(), "15m")
        url = "https://api.binance.com/api/v3/klines"
        collected: List[list] = []
        remaining = max(50, int(bars))
        end_time_ms: Optional[int] = None

        try:
            while remaining > 0:
                chunk = min(1000, remaining)
                params: Dict[str, Any] = {
                    "symbol": symbol,
                    "interval": interval,
                    "limit": chunk,
                }
                if end_time_ms is not None:
                    params["endTime"] = end_time_ms

                resp = self._session.get(url, params=params, timeout=7)
                if resp.status_code != 200:
                    break
                rows = resp.json()
                if not isinstance(rows, list) or not rows:
                    break
                collected = rows + collected
                remaining -= len(rows)
                if len(rows) < chunk:
                    break
                end_time_ms = int(rows[0][0]) - 1
        except Exception as exc:
            logger.debug("Binance klines fetch failed (%s %s): %s", symbol, interval, exc)
            return pd.DataFrame()

        if len(collected) < 30:
            return pd.DataFrame()

        df = pd.DataFrame(
            {
                "time": [int(r[0]) // 1000 for r in collected],
                "open": [float(r[1]) for r in collected],
                "high": [float(r[2]) for r in collected],
                "low": [float(r[3]) for r in collected],
                "close": [float(r[4]) for r in collected],
                "volume": [float(r[5]) for r in collected],
            }
        )
        return _standardize_ohlcv(df).tail(bars)

    def _fetch_binance_btc(
        self, timeframes: Tuple[str, ...], bars: int = 400
    ) -> Optional[Tuple[str, Dict[str, pd.DataFrame], float, float, float]]:
        if not self.config.use_binance_public:
            return None

        sym = self.config.binance_symbol
        candles: Dict[str, pd.DataFrame] = {}
        for tf in timeframes:
            df = self._fetch_binance_klines(sym, tf, bars=bars)
            if df.empty or len(df) < 50:
                return None
            candles[tf] = df

        bid = float(candles[timeframes[0]]["close"].iloc[-1])
        ask = round(bid + 2.0, 2)
        try:
            resp = self._session.get(
                "https://api.binance.com/api/v3/ticker/bookTicker",
                params={"symbol": sym},
                timeout=5,
            )
            if resp.status_code == 200:
                book = resp.json()
                bid = float(book.get("bidPrice", bid))
                ask = float(book.get("askPrice", ask))
        except Exception:
            pass

        spread_usd = round(max(0.01, ask - bid), 2)
        return sym, candles, round(bid, 2), round(ask, 2), spread_usd

    def fetch_derivatives_snapshot(self, allow_network: bool = True) -> Dict[str, Any]:
        """Fetch live Bitcoin perpetual futures metrics from Binance Futures public REST API."""
        if not allow_network:
            return {"available": False, "source": "offline"}

        sym = self.config.binance_symbol
        fapi = "https://fapi.binance.com"
        out: Dict[str, Any] = {"available": False, "source": f"BinanceFutures:{sym}"}
        got_any = False

        # 1. Funding Rate + Mark/Index Basis
        try:
            r = self._session.get(f"{fapi}/fapi/v1/premiumIndex", params={"symbol": sym}, timeout=5)
            if r.status_code == 200:
                d = r.json()
                mark = float(d.get("markPrice", 0.0))
                index = float(d.get("indexPrice", 0.0))
                funding_pct = float(d.get("lastFundingRate", 0.0)) * 100.0
                basis_pct = ((mark - index) / index * 100.0) if index > 0 else 0.0
                out["funding_rate_pct"] = round(funding_pct, 4)
                out["mark_price"] = round(mark, 2)
                out["index_price"] = round(index, 2)
                out["basis_pct"] = round(basis_pct, 4)
                got_any = True
        except Exception as exc:
            logger.debug("Binance premiumIndex fetch failed: %s", exc)

        # 2. Open Interest & 4h OI Change
        try:
            r = self._session.get(
                f"{fapi}/futures/data/openInterestHist",
                params={"symbol": sym, "period": "1h", "limit": 6},
                timeout=5,
            )
            if r.status_code == 200:
                rows = r.json()
                if isinstance(rows, list) and len(rows) >= 2:
                    oi_now = float(rows[-1].get("sumOpenInterest", 0.0))
                    oi_prev = float(rows[max(0, len(rows) - 5)].get("sumOpenInterest", oi_now))
                    oi_chg = ((oi_now - oi_prev) / max(oi_prev, 1e-6)) * 100.0
                    out["open_interest_btc"] = round(oi_now, 1)
                    out["oi_change_4h_pct"] = round(oi_chg, 2)
                    got_any = True
        except Exception as exc:
            logger.debug("Binance openInterestHist fetch failed: %s", exc)

        # 3. Global Long/Short Account Ratio
        try:
            r = self._session.get(
                f"{fapi}/futures/data/globalLongShortAccountRatio",
                params={"symbol": sym, "period": "15m", "limit": 2},
                timeout=5,
            )
            if r.status_code == 200:
                rows = r.json()
                if isinstance(rows, list) and rows:
                    out["long_short_ratio"] = round(float(rows[-1].get("longShortRatio", 1.0)), 3)
                    got_any = True
        except Exception as exc:
            logger.debug("Binance globalLongShortAccountRatio fetch failed: %s", exc)

        # 4. Taker Buy/Sell Volume Ratio
        try:
            r = self._session.get(
                f"{fapi}/futures/data/takerlongshortRatio",
                params={"symbol": sym, "period": "15m", "limit": 2},
                timeout=5,
            )
            if r.status_code == 200:
                rows = r.json()
                if isinstance(rows, list) and rows:
                    out["taker_buy_sell_ratio"] = round(float(rows[-1].get("buySellRatio", 1.0)), 3)
                    got_any = True
        except Exception as exc:
            logger.debug("Binance takerlongshortRatio fetch failed: %s", exc)

        out["available"] = got_any
        return out

    # ------------------------------------------------------------------
    # yfinance Public Fallback + Intermarket Cross-Assets
    # ------------------------------------------------------------------
    def _fetch_yfinance_series(self, ticker: str, interval: str, period: str) -> pd.DataFrame:
        try:
            import yfinance as yf  # type: ignore

            raw = yf.download(
                tickers=ticker,
                interval=interval,
                period=period,
                progress=False,
                auto_adjust=False,
                threads=False,
            )
            return _standardize_ohlcv(raw)
        except Exception as exc:
            logger.debug("yfinance fetch failed for %s (%s/%s): %s", ticker, interval, period, exc)
            return pd.DataFrame()

    def _fetch_yfinance_btc(
        self, timeframes: Tuple[str, ...], bars: int = 400
    ) -> Optional[Tuple[str, Dict[str, pd.DataFrame], float, float, float]]:
        if not self.config.use_public_fallback:
            return None

        candles: Dict[str, pd.DataFrame] = {}
        for tf in timeframes:
            interval, period = YFINANCE_TF_MAP.get(tf.upper(), ("15m", "30d"))
            df = self._fetch_yfinance_series("BTC-USD", interval, period)
            if df.empty or len(df) < 40:
                return None
            if tf.upper() == "H4":
                df = (
                    df.resample("4h")
                    .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
                    .dropna()
                )
            candles[tf] = df.tail(bars)

        last_close = float(candles[timeframes[0]]["close"].iloc[-1])
        return "BTC-USD", candles, round(last_close, 2), round(last_close + 12.0, 2), 12.0

    def fetch_intermarket(self, allow_network: bool = True) -> Dict[str, pd.DataFrame]:
        """Fetch correlated crypto & macro assets (ETH, NASDAQ, DXY, VIX, Gold)."""
        if not allow_network:
            return {}
        results: Dict[str, pd.DataFrame] = {}

        # Prefer Binance 1h ETHUSDT for real-time 24/7 ETH breadth
        if self.config.use_binance_public:
            eth_df = self._fetch_binance_klines("ETHUSDT", "H1", bars=160)
            if not eth_df.empty and len(eth_df) >= 25:
                results["ETH"] = eth_df

        for name, ticker in CRYPTO_INTERMARKET_TICKERS.items():
            if name in results:
                continue
            df = self._fetch_yfinance_series(ticker, interval="60m", period="15d")
            if not df.empty and len(df) >= 25:
                results[name] = df.tail(200)
        return results

    def fetch_training_history(
        self, timeframe: str = "M15", bars: int = 3000, offline_demo: bool = False
    ) -> Tuple[pd.DataFrame, str]:
        """Fetch extended historical BTC OHLCV data for AI Ensemble training & backtesting."""
        if not offline_demo:
            mt5_res = self._fetch_mt5_btc((timeframe,), bars=bars)
            if mt5_res is not None:
                return mt5_res[1][timeframe], f"MT5:{mt5_res[0]}"

            if self.config.use_binance_public:
                b_df = self._fetch_binance_klines(self.config.binance_symbol, timeframe, bars=bars)
                if not b_df.empty and len(b_df) >= 300:
                    return b_df.tail(bars), f"Binance:{self.config.binance_symbol}"

            interval, period = YFINANCE_TF_MAP.get(timeframe.upper(), ("15m", "60d"))
            if timeframe.upper() == "M15":
                period = "60d"
            elif timeframe.upper() == "H1":
                period = "730d"
            df = self._fetch_yfinance_series("BTC-USD", interval, period)
            if not df.empty and len(df) >= 300:
                if timeframe.upper() == "H4":
                    df = (
                        df.resample("4h")
                        .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
                        .dropna()
                    )
                return df.tail(bars), "yfinance:BTC-USD"

        logger.info("Using synthetic historical BTCUSD data (%s bars) for offline training/testing.", bars)
        return generate_synthetic_btc_ohlcv(bars=bars, timeframe=timeframe, seed=2026), "synthetic_demo"

    def get_market_context(self, bars: int = 400, offline_demo: bool = False) -> MarketContext:
        """Build complete multi-timeframe Bitcoin MarketContext for all 8 specialist robots."""
        tfs = (self.config.primary_tf, self.config.trend_tf, self.config.confirm_tf)
        now_utc = datetime.now(timezone.utc)

        if not offline_demo:
            mt5_res = self._fetch_mt5_btc(tfs, bars=bars)
            if mt5_res is not None:
                resolved, candles, bid, ask, spread = mt5_res
                return MarketContext(
                    symbol=self.config.symbol,
                    resolved_symbol=resolved,
                    timestamp_utc=now_utc,
                    data_source=f"MT5 ({resolved})",
                    primary_tf=self.config.primary_tf,
                    trend_tf=self.config.trend_tf,
                    confirm_tf=self.config.confirm_tf,
                    candles=candles,
                    bid=bid,
                    ask=ask,
                    spread_usd=spread,
                    intermarket=self.fetch_intermarket(allow_network=True),
                    derivatives=self.fetch_derivatives_snapshot(allow_network=True),
                )

            bin_res = self._fetch_binance_btc(tfs, bars=bars)
            if bin_res is not None:
                resolved, candles, bid, ask, spread = bin_res
                return MarketContext(
                    symbol=self.config.symbol,
                    resolved_symbol=resolved,
                    timestamp_utc=now_utc,
                    data_source=f"Binance ({resolved})",
                    primary_tf=self.config.primary_tf,
                    trend_tf=self.config.trend_tf,
                    confirm_tf=self.config.confirm_tf,
                    candles=candles,
                    bid=bid,
                    ask=ask,
                    spread_usd=spread,
                    intermarket=self.fetch_intermarket(allow_network=True),
                    derivatives=self.fetch_derivatives_snapshot(allow_network=True),
                )

            yf_res = self._fetch_yfinance_btc(tfs, bars=bars)
            if yf_res is not None:
                resolved, candles, bid, ask, spread = yf_res
                return MarketContext(
                    symbol=self.config.symbol,
                    resolved_symbol=resolved,
                    timestamp_utc=now_utc,
                    data_source=f"yfinance ({resolved})",
                    primary_tf=self.config.primary_tf,
                    trend_tf=self.config.trend_tf,
                    confirm_tf=self.config.confirm_tf,
                    candles=candles,
                    bid=bid,
                    ask=ask,
                    spread_usd=spread,
                    intermarket=self.fetch_intermarket(allow_network=True),
                    derivatives=self.fetch_derivatives_snapshot(allow_network=True),
                )

        # Deterministic offline synthetic fallback
        candles = {
            self.config.primary_tf: generate_synthetic_btc_ohlcv(bars=bars, timeframe=self.config.primary_tf, seed=301),
            self.config.trend_tf: generate_synthetic_btc_ohlcv(bars=bars, timeframe=self.config.trend_tf, seed=302),
            self.config.confirm_tf: generate_synthetic_btc_ohlcv(bars=bars, timeframe=self.config.confirm_tf, seed=303),
        }
        last_close = float(candles[self.config.primary_tf]["close"].iloc[-1])
        intermarket = {
            "ETH": generate_synthetic_btc_ohlcv(bars=120, timeframe="H1", seed=401, base_price=3350.0),
            "NDX": generate_synthetic_btc_ohlcv(bars=120, timeframe="H1", seed=402, base_price=19200.0),
            "DXY": generate_synthetic_btc_ohlcv(bars=120, timeframe="H1", seed=403, base_price=104.2),
            "VIX": generate_synthetic_btc_ohlcv(bars=120, timeframe="H1", seed=404, base_price=16.0),
            "GOLD": generate_synthetic_btc_ohlcv(bars=120, timeframe="H1", seed=405, base_price=2680.0),
        }
        return MarketContext(
            symbol=self.config.symbol,
            resolved_symbol=self.config.symbol,
            timestamp_utc=now_utc,
            data_source="synthetic_demo",
            primary_tf=self.config.primary_tf,
            trend_tf=self.config.trend_tf,
            confirm_tf=self.config.confirm_tf,
            candles=candles,
            bid=round(last_close, 2),
            ask=round(last_close + 14.0, 2),
            spread_usd=14.0,
            intermarket=intermarket,
            derivatives=generate_synthetic_derivatives(seed=501),
        )

    # ------------------------------------------------------------------
    # MT5 Live Account Summary & Trade Recap (for Telegram /mt5 & /rekap)
    # ------------------------------------------------------------------
    def get_mt5_account_summary(self) -> Dict[str, object]:
        if not self._try_connect_mt5():
            return {"connected": False, "reason": "MT5 lokal tidak terhubung."}

        mt5 = self._mt5_module
        acct = mt5.account_info()
        if acct is None:
            return {"connected": False, "reason": "Gagal membaca info akun MT5."}

        positions_raw = mt5.positions_get() or []
        positions = []
        floating_total = 0.0
        for p in positions_raw:
            pnl = float(getattr(p, "profit", 0.0)) + float(getattr(p, "swap", 0.0))
            floating_total += pnl
            ptype = "BUY" if int(getattr(p, "type", 0)) == 0 else "SELL"
            positions.append(
                {
                    "ticket": int(p.ticket),
                    "symbol": str(p.symbol),
                    "type": ptype,
                    "volume": float(p.volume),
                    "open_price": round(float(p.price_open), 2),
                    "current_price": round(float(p.price_current), 2),
                    "sl": round(float(p.sl), 2),
                    "tp": round(float(p.tp), 2),
                    "profit": round(pnl, 2),
                    "magic": int(getattr(p, "magic", 0)),
                }
            )

        return {
            "connected": True,
            "login": int(getattr(acct, "login", 0)),
            "server": str(getattr(acct, "server", "")),
            "currency": str(getattr(acct, "currency", "USD")),
            "balance": round(float(acct.balance), 2),
            "equity": round(float(acct.equity), 2),
            "margin_free": round(float(acct.margin_free), 2),
            "floating_pnl": round(floating_total, 2),
            "open_count": len(positions),
            "positions": positions,
        }

    def get_mt5_trade_recap(self) -> Dict[str, object]:
        if not self._try_connect_mt5():
            return {"connected": False, "reason": "MT5 lokal tidak terhubung."}

        mt5 = self._mt5_module
        now_utc = datetime.now(timezone.utc)
        query_end = now_utc + timedelta(hours=24)
        today_start = now_utc.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=4)
        week_start = now_utc - timedelta(days=7)

        def _is_btc_deal(deal: object) -> bool:
            sym = str(getattr(deal, "symbol", "")).upper()
            magic = int(getattr(deal, "magic", 0))
            return ("BTC" in sym) or ("BITCOIN" in sym) or (magic == 20260701)

        def _summarize(dt_from: datetime, btc_only: bool = True) -> Dict[str, object]:
            deals = mt5.history_deals_get(dt_from, query_end) or []
            wins = 0
            losses = 0
            gross_profit = 0.0
            gross_loss = 0.0
            net_pnl = 0.0
            for d in deals:
                deal_type = int(getattr(d, "type", -1))
                entry_type = int(getattr(d, "entry", -1))
                if deal_type not in (0, 1) or entry_type not in (1, 2, 3):
                    continue
                if btc_only and not _is_btc_deal(d):
                    continue
                pnl = (
                    float(getattr(d, "profit", 0.0))
                    + float(getattr(d, "swap", 0.0))
                    + float(getattr(d, "commission", 0.0))
                )
                net_pnl += pnl
                if pnl >= 0:
                    wins += 1
                    gross_profit += pnl
                else:
                    losses += 1
                    gross_loss += abs(pnl)
            total = wins + losses
            win_rate = round((wins / total) * 100.0, 1) if total > 0 else 0.0
            pf = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (99.0 if gross_profit > 0 else 0.0)
            return {
                "trades": total,
                "wins": wins,
                "losses": losses,
                "win_rate_pct": win_rate,
                "profit_factor": pf,
                "net_pnl": round(net_pnl, 2),
            }

        acct = mt5.account_info()
        currency = str(getattr(acct, "currency", "USD")) if acct is not None else "USD"
        return {
            "connected": True,
            "login": int(getattr(acct, "login", 0)) if acct is not None else 0,
            "currency": currency,
            "today": _summarize(today_start, btc_only=True),
            "last_7d": _summarize(week_start, btc_only=True),
            "account_today": _summarize(today_start, btc_only=False),
            "account_7d": _summarize(week_start, btc_only=False),
        }

    def get_btc_position_state(self) -> Dict[str, Any]:
        """Lightweight MT5 check for active BTC open positions and latest closed BTC deal (TP/SL)."""
        if not self._try_connect_mt5():
            return {"connected": False, "open_btc_count": 0, "latest_closed_deal": None}

        mt5 = self._mt5_module

        def _is_btc(obj: object) -> bool:
            sym = str(getattr(obj, "symbol", "")).upper()
            magic = int(getattr(obj, "magic", 0))
            return ("BTC" in sym) or ("BITCOIN" in sym) or (magic == 20260701)

        open_raw = mt5.positions_get() or []
        open_btc = [p for p in open_raw if _is_btc(p)]

        latest_closed = None
        if not open_btc:
            now_utc = datetime.now(timezone.utc)
            deals = mt5.history_deals_get(now_utc - timedelta(hours=24), now_utc + timedelta(hours=24)) or []
            closed_btc = []
            for d in deals:
                if int(getattr(d, "type", -1)) not in (0, 1):
                    continue
                if int(getattr(d, "entry", -1)) not in (1, 2, 3):
                    continue
                if not _is_btc(d):
                    continue
                closed_btc.append(d)

            if closed_btc:
                d = max(closed_btc, key=lambda x: int(getattr(x, "time", 0)))
                pnl = (
                    float(getattr(d, "profit", 0.0))
                    + float(getattr(d, "swap", 0.0))
                    + float(getattr(d, "commission", 0.0))
                )
                reason_code = int(getattr(d, "reason", -1))
                # MT5 DEAL_REASON_SL = 4, DEAL_REASON_TP = 5
                if reason_code == 5:
                    close_reason = "TP"
                elif reason_code == 4:
                    close_reason = "SL"
                else:
                    close_reason = "TP/PROFIT" if pnl >= 0 else "SL/LOSS"

                acct = mt5.account_info()
                currency = str(getattr(acct, "currency", "USD")) if acct is not None else "USD"
                latest_closed = {
                    "ticket": int(getattr(d, "ticket", 0)),
                    "symbol": str(getattr(d, "symbol", self.config.symbol)),
                    "volume": float(getattr(d, "volume", 0.0)),
                    "price": round(float(getattr(d, "price", 0.0)), 2),
                    "profit": round(pnl, 2),
                    "currency": currency,
                    "reason": close_reason,
                }

        return {
            "connected": True,
            "open_btc_count": len(open_btc),
            "latest_closed_deal": latest_closed,
        }

    def shutdown(self) -> None:
        if self._mt5_connected and self._mt5_module is not None:
            try:
                self._mt5_module.shutdown()
            except Exception:
                pass
            self._mt5_connected = False
