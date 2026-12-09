"""End-to-end automated tests for Bitcoin AI Multi-Robot Trading System (BTCUSD)."""

from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException
import pytest

from ai.backtester import backtest_neural_network
from ai.trainer import train_bitcoin_neural_network
from config import TradingConfig
from core.data_provider import MarketDataProvider, generate_synthetic_btc_ohlcv
from core.indicators import enrich_dataframe, nearest_psychological_level
from core.models import Direction, RobotVote
from engine.consensus import ConsensusEngine
from integrations.bridge_server import (
    ExecutionReport,
    ModeUpdate,
    RobotConfigItem,
    RobotConfigUpdate,
    create_bridge_app,
)
from integrations.telegram_notifier import TelegramNotifier
from main import BitcoinTradingOrchestrator
from robots.derivatives_robot import DerivativesRobot
from robots.sentiment_fng_robot import score_headline_for_btc
from robots.smc_robot import SMCLiquidityRobot


def _make_test_config(tmp_path: Path) -> TradingConfig:
    cfg = TradingConfig(
        mt5_enabled=False,
        use_binance_public=False,
        use_public_fallback=False,
        telegram_enabled=False,
        nn_model_path=tmp_path / "btc_test_nn.pt",
        database_path=tmp_path / "btc_signals_test.db",
        mt5_common_files_dir=tmp_path / "mt5_common",
        bridge_api_key="btc-test-key-123",
        entry_control_mode="auto",
        min_signal_confidence=56.0,
        auto_trade_min_confidence=62.0,
    )
    cfg.ensure_directories()
    return cfg


def test_btc_indicators_vwap_and_psych_levels() -> None:
    df = generate_synthetic_btc_ohlcv(bars=250, timeframe="M15", seed=7)
    assert len(df) == 250
    en = enrich_dataframe(df)
    for col in [
        "ema_9",
        "ema_21",
        "ema_50",
        "ema_200",
        "vwap_48",
        "rsi_14",
        "macd_hist",
        "atr_14",
        "adx_14",
        "bb_pos",
        "vol_ratio",
    ]:
        assert col in en.columns
        assert not en[col].isna().any()

    lvl, dist_pct = nearest_psychological_level(92150.0, step=1000.0)
    assert lvl == 92000.0
    assert dist_pct > 0.0


def test_btc_sentiment_lexicon_polarity() -> None:
    bull = score_headline_for_btc("Bitcoin surges on record BlackRock spot ETF inflow and institutional adoption")
    bear = score_headline_for_btc("Bitcoin crashes amid massive ETF outflow, SEC lawsuit and liquidation cascade")
    assert bull > 0.45
    assert bear < -0.45


def test_derivatives_robot_short_squeeze_and_extreme_funding_veto(tmp_path: Path) -> None:
    cfg = _make_test_config(tmp_path)
    provider = MarketDataProvider(cfg)
    ctx = provider.get_market_context(bars=150, offline_demo=True)

    # Case 1: Negative funding + rising OI + aggressive taker buys -> Bullish short squeeze setup
    ctx.derivatives = {
        "available": True,
        "source": "unit_test",
        "funding_rate_pct": -0.032,
        "oi_change_4h_pct": 3.5,
        "long_short_ratio": 0.72,
        "taker_buy_sell_ratio": 1.24,
        "basis_pct": 0.02,
    }
    robot = DerivativesRobot(cfg)
    vote = robot.analyze(ctx)
    assert vote.available is True
    assert vote.direction == Direction.BUY
    assert vote.veto_trade is False
    assert vote.details["funding_tag"] == "SHORT_SQUEEZE_ZONE"

    # Case 2: Extreme overheated funding >= 0.10% triggers safety veto
    ctx.derivatives["funding_rate_pct"] = 0.145
    veto_vote = robot.analyze(ctx)
    assert veto_vote.veto_trade is True
    assert "Funding Rate Ekstrem" in veto_vote.veto_reason


def test_pytorch_btc_nn_training_inference_and_backtest(tmp_path: Path) -> None:
    cfg = _make_test_config(tmp_path)
    df = generate_synthetic_btc_ohlcv(bars=500, timeframe="M15", seed=99)

    metrics = train_bitcoin_neural_network(
        df=df,
        save_path=cfg.nn_model_path,
        seq_len=24,
        horizon=10,
        epochs=5,
        batch_size=32,
        device="cpu",
        data_source="unit_test",
    )
    assert cfg.nn_model_path.exists()
    assert metrics["train_samples"] > 100
    assert metrics["val_samples"] > 20
    assert "gbdt_directional_accuracy_pct" in metrics
    assert "linear_directional_accuracy_pct" in metrics
    assert "blend_nn_weight" in metrics
    assert "blend_linear_weight" in metrics

    bt = backtest_neural_network(df=df, model_path=cfg.nn_model_path, min_prob=0.38, min_margin=0.05)
    assert bt["mode"] == "AI_ENSEMBLE"
    assert "win_rate_pct" in bt
    assert "max_drawdown_pct" in bt


def test_consensus_veto_and_btc_scaled_risk_levels(tmp_path: Path) -> None:
    cfg = _make_test_config(tmp_path)
    provider = MarketDataProvider(cfg)
    ctx = provider.get_market_context(bars=220, offline_demo=True)

    strong_buy_votes = [
        RobotVote("technical", "Tech", Direction.BUY, 0.82, 0.08, 0.10, 82.0, 0.74, True, False, "", "Bullish VWAP"),
        RobotVote("neural_network", "NN", Direction.BUY, 0.78, 0.10, 0.12, 78.0, 0.68, True, False, "", "AI Buy"),
        RobotVote("derivatives", "Deriv", Direction.BUY, 0.76, 0.10, 0.14, 76.0, 0.64, True, False, "", "Short squeeze"),
        RobotVote("crypto_macro", "Macro", Direction.WAIT, 0.25, 0.25, 0.50, 50.0, 0.0, True, True, "FOMC Blackout", "News"),
    ]

    engine = ConsensusEngine(cfg)
    sig = engine.aggregate(ctx, strong_buy_votes)
    assert sig.decision == Direction.BUY
    assert sig.buy_confidence > sig.sell_confidence
    assert sig.risk_levels is not None
    assert sig.risk_levels.stop_loss < sig.risk_levels.entry < sig.risk_levels.tp1 < sig.risk_levels.tp2 < sig.risk_levels.tp3
    # Bitcoin SL distance must be realistically scaled (hundreds of USD, not Gold's $1)
    assert sig.risk_levels.sl_distance > 100.0
    assert sig.risk_levels.sl_pct >= 0.15
    # FOMC veto must block auto-trade
    assert sig.auto_trade_allowed is False
    assert "FOMC Blackout" in sig.blocked_reason


def test_full_orchestrator_telegram_and_bridge_api(tmp_path: Path) -> None:
    cfg = _make_test_config(tmp_path)
    df = generate_synthetic_btc_ohlcv(bars=450, timeframe="M15", seed=123)
    train_bitcoin_neural_network(
        df=df,
        save_path=cfg.nn_model_path,
        seq_len=24,
        horizon=10,
        epochs=4,
        batch_size=32,
        device="cpu",
        data_source="unit_test",
    )

    orch = BitcoinTradingOrchestrator(cfg)
    signal = orch.run_single_scan(offline_demo=True, notify=False)
    assert len(signal.votes) == 9
    assert signal.signal_id.startswith("BTC-")
    assert abs((signal.buy_confidence + signal.sell_confidence + signal.neutral_confidence) - 100.0) <= 0.2
    assert signal.funding_rate_pct is not None
    assert signal.fear_greed_index is not None

    # Check MT5 Common File sync (distinct from gold_ai_signal.json)
    mt5_file = cfg.mt5_common_files_dir / "btc_ai_signal.json"
    assert mt5_file.exists()

    # Check Telegram message formatting
    notifier = TelegramNotifier(cfg)
    msg = notifier.format_message(signal)
    assert "BITCOIN AI MULTI-ROBOT SIGNAL" in msg
    assert signal.signal_id in msg

    # Check FastAPI MT5 Bridge & Dashboard routes directly
    app = create_bridge_app(
        cfg,
        orch.store,
        scan_callback=lambda: orch.run_single_scan(offline_demo=True, notify=False),
        dashboard_callback=orch.get_dashboard_state,
        robot_update_callback=lambda items: orch.update_robots(items, offline_demo=True),
        mode_update_callback=lambda mode: orch.set_trading_mode(mode, offline_demo=True),
    )
    routes = {r.path: r.endpoint for r in app.routes if hasattr(r, "endpoint")}

    health_res = routes["/health"]()
    assert health_res["status"] == "ok"
    assert health_res["symbol"] == "BTCUSD"
    assert health_res["has_signal"] is True

    with pytest.raises(HTTPException) as exc_info:
        routes["/api/v1/signal/latest"](x_api_key=None, api_key=None)
    assert exc_info.value.status_code == 401

    body = routes["/api/v1/signal/latest"](x_api_key=None, api_key="btc-test-key-123")
    assert body["signal_id"] == signal.signal_id
    assert "funding_rate_pct" in body
    assert "fear_greed_index" in body
    assert "deriv_dir" in body
    assert "sr_dir" in body
    assert "risk_scale" in body

    # Mode switching scalping / intraday / swing
    sw_dash = routes["/api/v1/dashboard/mode"](ModeUpdate(mode="swing"))
    assert sw_dash["trading_mode"] == "swing"
    assert sw_dash["timeframes"] == "H1/H4/D1"

    # Toggle robots dynamically
    updated = routes["/api/v1/dashboard/robots"](
        RobotConfigUpdate(
            robots=[
                RobotConfigItem(name="technical", enabled=True, weight=0.4),
                RobotConfigItem(name="derivatives", enabled=True, weight=0.4),
                RobotConfigItem(name="sentiment_fng", enabled=False, weight=0.1),
            ]
        )
    )
    assert len(updated["signal"]["votes"]) == 8

    exec_res = routes["/api/v1/execution"](
        report=ExecutionReport(
            signal_id=signal.signal_id,
            status="EXECUTED",
            ticket=554433,
            action="BUY",
            volume=0.02,
            fill_price=92510.0,
            sl=91700.0,
            tp=94100.0,
            message="OK",
        ),
        x_api_key=None,
        api_key="btc-test-key-123",
    )
    assert exec_res["status"] == "recorded"


def test_telegram_interactive_bot_derivatives_and_security(tmp_path: Path) -> None:
    from integrations.telegram_bot import TELEGRAM_MENU_COMMANDS, TelegramBotController

    cfg = _make_test_config(tmp_path)
    cfg.telegram_enabled = True
    cfg.telegram_bot_token = "123456:BTCTOKEN"
    cfg.telegram_chat_id = "999888777"

    orch = BitcoinTradingOrchestrator(cfg)
    orch.run_single_scan(offline_demo=True, notify=False)

    sent_calls = []

    class _DummyResp:
        status_code = 200

        def json(self):
            return {"ok": True, "result": True}

    def _fake_post(url, json=None, timeout=10):
        sent_calls.append((url, json))
        return _DummyResp()

    bot = TelegramBotController(cfg, orch, offline_demo=True, http_post=_fake_post)
    assert bot.register_menu_commands() is True
    assert len(sent_calls[-1][1]["commands"]) == len(TELEGRAM_MENU_COMMANDS)

    # Reject unauthorized user
    assert bot.handle_update({"message": {"chat": {"id": 111222333}, "text": "/pause"}}) is False
    assert orch.auto_trade_paused is False

    # Authorized /derivatives displays live funding & fear/greed
    assert bot.handle_update({"message": {"chat": {"id": 999888777}, "text": "/derivatives"}}) is True
    assert "Funding Rate" in sent_calls[-1][1]["text"]
    assert "FEAR &amp; GREED" in sent_calls[-1][1]["text"]

    # Authorized /pause locks MT5 auto_trade_allowed = 0
    assert bot.handle_update({"message": {"chat": {"id": 999888777}, "text": "/pause"}}) is True
    assert orch.auto_trade_paused is True
    mt5_payload = orch.store.get_latest_mt5_payload()
    assert mt5_payload is not None and mt5_payload["auto_trade_allowed"] == 0


def test_smc_btc_liquidity_sweep_detection(tmp_path: Path) -> None:
    cfg = _make_test_config(tmp_path)
    provider = MarketDataProvider(cfg)
    ctx = provider.get_market_context(bars=120, offline_demo=True)

    # Craft a clean discount-zone Long Liquidation Sweep on the final candle
    df = ctx.candles[cfg.primary_tf].copy()
    prior_low = float(df.iloc[-30:-5]["low"].min())
    last_idx = df.index[-1]
    df.loc[last_idx, "open"] = prior_low + 80.0
    df.loc[last_idx, "low"] = prior_low - 450.0
    df.loc[last_idx, "close"] = prior_low + 320.0
    df.loc[last_idx, "high"] = prior_low + 390.0
    ctx.candles[cfg.primary_tf] = df
    ctx.candles[cfg.trend_tf] = df  # Keep dealing-range consistent in discount zone

    smc = SMCLiquidityRobot(cfg)
    vote = smc.analyze(ctx)
    assert vote.available is True
    assert "LONG_LIQ_SWEEP" in str(vote.details.get("liquidity_sweep", ""))
    assert vote.score > 0.0


def test_mt5_trade_recap_filters_btc_only_vs_gold(tmp_path: Path) -> None:
    from types import SimpleNamespace

    cfg = _make_test_config(tmp_path)
    provider = MarketDataProvider(cfg)

    fake_deals = [
        SimpleNamespace(symbol="XAUUSD.vxc", magic=20260601, type=0, entry=1, profit=120.0, swap=0.0, commission=0.0),
        SimpleNamespace(symbol="XAUUSD.vxc", magic=20260601, type=1, entry=1, profit=80.0, swap=0.0, commission=0.0),
        SimpleNamespace(symbol="BTCUSD.vxc", magic=20260701, type=0, entry=1, profit=45.0, swap=-1.0, commission=0.0),
    ]

    class _FakeMT5:
        def account_info(self):
            return SimpleNamespace(login=123456, currency="USC")

        def history_deals_get(self, dt_from, dt_to):
            return fake_deals

    provider._try_connect_mt5 = lambda: True  # type: ignore[method-assign]
    provider._mt5_module = _FakeMT5()

    recap = provider.get_mt5_trade_recap()
    assert recap["connected"] is True
    assert recap["login"] == 123456
    # BTC-only recap must exclude XAUUSD deals
    assert recap["today"]["trades"] == 1
    assert recap["today"]["net_pnl"] == 44.0
    # Account-wide recap still tracks all symbols combined
    assert recap["account_today"]["trades"] == 3
    assert recap["account_today"]["net_pnl"] == 244.0


def test_consensus_strong_3robot_majority_beats_single_weak_dissent(tmp_path: Path) -> None:
    """Regression: 3 strong SELL robots must not be paralyzed into WAIT by 1 weak BUY dissent."""
    cfg = _make_test_config(tmp_path)
    provider = MarketDataProvider(cfg)
    ctx = provider.get_market_context(bars=220, offline_demo=True)

    crash_votes = [
        RobotVote("technical", "Tech", Direction.SELL, 0.08, 0.68, 0.24, 68.0, -0.585, True, False, "", "Bear MTF"),
        RobotVote("neural_network", "AI", Direction.BUY, 0.45, 0.20, 0.35, 45.0, 0.314, True, False, "", "Weak bounce"),
        RobotVote("derivatives", "Deriv", Direction.SELL, 0.12, 0.56, 0.32, 56.0, -0.402, True, False, "", "Bear OI"),
        RobotVote("volatility_247", "Vol", Direction.SELL, 0.06, 0.74, 0.20, 74.0, -0.710, True, False, "", "Bear impulse"),
        RobotVote("smc_liquidity", "SMC", Direction.WAIT, 0.08, 0.08, 0.84, 84.0, -0.028, True, False, "", "Neutral"),
        RobotVote("crypto_macro", "Macro", Direction.WAIT, 0.08, 0.10, 0.82, 82.0, -0.088, True, False, "", "Neutral"),
        RobotVote("sentiment_fng", "Sent", Direction.WAIT, 0.12, 0.25, 0.63, 63.0, -0.212, True, False, "", "Bearish lean"),
    ]
    engine = ConsensusEngine(cfg)
    sig = engine.aggregate(ctx, crash_votes)
    assert sig.decision == Direction.SELL
    assert sig.sell_confidence >= 56.0
    assert sig.sell_confidence > sig.buy_confidence + 20.0


def test_btc_sr_price_action_breakout_rejection_and_floor_guard(tmp_path: Path) -> None:
    from robots.sr_price_action_robot import SRPriceActionRobot

    cfg = _make_test_config(tmp_path)
    provider = MarketDataProvider(cfg)
    ctx = provider.get_market_context(bars=120, offline_demo=True)

    sr_robot = SRPriceActionRobot(cfg)
    base_df = ctx.candles[cfg.primary_tf].copy()
    prior = base_df.iloc[-48:-3]
    res = float(prior["high"].max())
    sup = float(prior["low"].min())
    vol_avg = float(base_df["volume"].iloc[-22:-2].mean())

    # 1. Resistance Breakout + Strong Volume -> BUY
    df_bo = base_df.copy()
    df_bo.iloc[-3, df_bo.columns.get_loc("close")] = res - 40.0
    df_bo.iloc[-2, df_bo.columns.get_loc("open")] = res - 20.0
    df_bo.iloc[-2, df_bo.columns.get_loc("low")] = res - 60.0
    df_bo.iloc[-2, df_bo.columns.get_loc("high")] = res + 620.0
    df_bo.iloc[-2, df_bo.columns.get_loc("close")] = res + 550.0
    df_bo.iloc[-2, df_bo.columns.get_loc("volume")] = vol_avg * 1.8
    df_bo.iloc[-1, df_bo.columns.get_loc("close")] = res + 580.0
    ctx.candles[cfg.primary_tf] = df_bo
    v_bo = sr_robot.analyze(ctx)
    assert v_bo.direction == Direction.BUY
    assert v_bo.details["setup"] == "RESISTANCE_BREAKOUT_BUY"
    assert v_bo.score >= 0.85

    # 2. Resistance Rejection / Bull-Trap Fakeout -> SELL
    df_rej = base_df.copy()
    df_rej.iloc[-3, df_rej.columns.get_loc("open")] = res - 250.0
    df_rej.iloc[-3, df_rej.columns.get_loc("close")] = res - 30.0
    df_rej.iloc[-2, df_rej.columns.get_loc("open")] = res - 20.0
    df_rej.iloc[-2, df_rej.columns.get_loc("high")] = res + 320.0
    df_rej.iloc[-2, df_rej.columns.get_loc("low")] = res - 380.0
    df_rej.iloc[-2, df_rej.columns.get_loc("close")] = res - 310.0
    df_rej.iloc[-1, df_rej.columns.get_loc("close")] = res - 330.0
    ctx.candles[cfg.primary_tf] = df_rej
    v_rej = sr_robot.analyze(ctx)
    assert v_rej.direction == Direction.SELL
    assert v_rej.details["setup"] == "RESISTANCE_REJECTION_SELL"

    # 3. Support Rejection / Bear-Trap Fakeout -> BUY
    df_sup_rej = base_df.copy()
    df_sup_rej.iloc[-3, df_sup_rej.columns.get_loc("open")] = sup + 250.0
    df_sup_rej.iloc[-3, df_sup_rej.columns.get_loc("close")] = sup + 30.0
    df_sup_rej.iloc[-2, df_sup_rej.columns.get_loc("open")] = sup + 20.0
    df_sup_rej.iloc[-2, df_sup_rej.columns.get_loc("low")] = sup - 320.0
    df_sup_rej.iloc[-2, df_sup_rej.columns.get_loc("high")] = sup + 380.0
    df_sup_rej.iloc[-2, df_sup_rej.columns.get_loc("close")] = sup + 310.0
    df_sup_rej.iloc[-1, df_sup_rej.columns.get_loc("close")] = sup + 330.0
    ctx.candles[cfg.primary_tf] = df_sup_rej
    v_sup = sr_robot.analyze(ctx)
    assert v_sup.direction == Direction.BUY
    assert v_sup.details["setup"] == "SUPPORT_REJECTION_BUY"

    # 4. Consensus Floor Guard blocks chasing SELL right above unbroken Support
    votes = [
        RobotVote("technical", "Tech", Direction.SELL, 0.08, 0.80, 0.12, 80.0, -0.75, True, False, "", "Bear"),
        RobotVote("neural_network", "NN", Direction.SELL, 0.10, 0.76, 0.14, 76.0, -0.68, True, False, "", "AI Sell"),
        RobotVote(
            "sr_price_action",
            "S/R",
            Direction.WAIT,
            0.08,
            0.08,
            0.84,
            84.0,
            0.0,
            True,
            False,
            "",
            "Tepat di atas Support",
            details={"floor_warning": True, "support": sup, "resistance": res},
        ),
    ]
    engine = ConsensusEngine(cfg)
    sig = engine.aggregate(ctx, votes)
    assert sig.decision == Direction.SELL
    assert sig.auto_trade_allowed is False
    assert "S/R Guard" in sig.blocked_reason


def test_telegram_threshold_55_and_mute_while_in_trade(tmp_path: Path) -> None:
    from core.models import TradeSignal

    cfg = _make_test_config(tmp_path)
    cfg.telegram_enabled = True
    cfg.telegram_bot_token = "123:TEST"
    cfg.telegram_chat_id = "999"
    cfg.telegram_min_confidence = 55.0
    cfg.telegram_mute_while_in_trade = True

    notifier = TelegramNotifier(cfg)

    def _sig(dec: Direction, conf: float) -> TradeSignal:
        return TradeSignal(
            signal_id=TradeSignal.new_id(),
            timestamp_utc="2026-12-07T00:00:00+00:00",
            epoch_utc=1796601600,
            symbol="BTCUSD",
            timeframe="M15",
            decision=dec,
            buy_confidence=conf if dec == Direction.BUY else 15.0,
            sell_confidence=conf if dec == Direction.SELL else 15.0,
            neutral_confidence=max(0.0, 100.0 - conf - 15.0),
            final_confidence=conf,
            composite_score=0.5,
            auto_trade_allowed=True,
            blocked_reason="",
            data_source="unit_test",
            current_price=44000.0,
            spread_usd=30.0,
            risk_levels=None,
            votes=[],
            summary_text="Test",
        )

    # 1. WAIT and <= 55% BUY/SELL must NOT be sent automatically
    assert notifier.should_send(_sig(Direction.WAIT, 80.0)) is False
    assert notifier.should_send(_sig(Direction.BUY, 55.0)) is False
    assert notifier.should_send(_sig(Direction.SELL, 54.9)) is False
    assert notifier.should_send(_sig(Direction.BUY, 55.1)) is True
    assert notifier.should_send(_sig(Direction.SELL, 64.0)) is True

    # 2. Orchestrator mutes Telegram while open BTC position exists, then wakes up on TP/SL close
    orch = BitcoinTradingOrchestrator(cfg)
    provider = MarketDataProvider(cfg)
    demo_ctx = provider.get_market_context(bars=120, offline_demo=True)
    orch.data_provider.get_market_context = lambda bars=400, offline_demo=False: demo_ctx  # type: ignore[method-assign]

    sent_signals = []
    closed_notices = []
    orch.telegram.send_signal = lambda s, force=False: sent_signals.append((s.signal_id, force)) or True  # type: ignore[method-assign]
    orch.telegram.send_trade_closed_notice = lambda deal, next_signal=None: closed_notices.append(deal) or True  # type: ignore[method-assign]

    # Step A: Active BTC position open -> scan runs, but NO Telegram signal sent
    orch.data_provider.get_btc_position_state = lambda: {  # type: ignore[method-assign]
        "connected": True,
        "open_btc_count": 1,
        "latest_closed_deal": None,
    }
    orch.run_single_scan(offline_demo=False, notify=True)
    assert orch._in_btc_trade is True
    assert len(sent_signals) == 0
    assert len(closed_notices) == 0

    # Step B: Position hits TP -> closed notice sent + fresh analysis allowed immediately
    orch.data_provider.get_btc_position_state = lambda: {  # type: ignore[method-assign]
        "connected": True,
        "open_btc_count": 0,
        "latest_closed_deal": {
            "ticket": 778899,
            "symbol": "BTCUSD.vxc",
            "volume": 0.02,
            "price": 45200.0,
            "profit": 18.5,
            "currency": "USC",
            "reason": "TP",
        },
    }
    orch.run_single_scan(offline_demo=False, notify=True)
    assert orch._in_btc_trade is False
    assert len(closed_notices) == 1
    assert closed_notices[0]["reason"] == "TP"
    assert len(sent_signals) == 1


def test_trend_guard_blocks_counter_trend_sell_and_weekend_skips_tradfi(tmp_path: Path) -> None:
    from datetime import datetime, timezone
    import numpy as np
    import pandas as pd
    from robots.crypto_macro_robot import CryptoMacroRobot

    cfg = _make_test_config(tmp_path)
    provider = MarketDataProvider(cfg)
    ctx = provider.get_market_context(bars=120, offline_demo=True)

    # Craft a strong roaring uptrend ($41k -> $47k) on both primary_tf and trend_tf
    for tf in (cfg.primary_tf, cfg.trend_tf):
        df = ctx.candles[tf].copy()
        trend_prices = np.linspace(41000.0, 47400.0, len(df))
        df["open"] = trend_prices - 40.0
        df["close"] = trend_prices
        df["high"] = trend_prices + 60.0
        df["low"] = trend_prices - 80.0
        ctx.candles[tf] = df
    ctx.bid = 47400.0
    ctx.ask = 47430.0

    # Even if two robots vote moderate SELL (65%) against a roaring bull trend, Trend Guard must block auto-trade!
    counter_sell_votes = [
        RobotVote("neural_network", "AI", Direction.SELL, 0.14, 0.66, 0.20, 66.0, -0.55, True, False, "", "Stale bear"),
        RobotVote("smc_liquidity", "SMC", Direction.SELL, 0.14, 0.64, 0.22, 64.0, -0.52, True, False, "", "Premium"),
    ]
    engine = ConsensusEngine(cfg)
    sig = engine.aggregate(ctx, counter_sell_votes)
    assert sig.decision == Direction.SELL
    assert sig.auto_trade_allowed is False
    assert "Trend Guard" in sig.blocked_reason

    # On Saturday UTC, CryptoMacroRobot must skip closed TradFi (NDX/DXY/VIX/GOLD) and only score live 24/7 ETH
    ctx.timestamp_utc = datetime(2026, 12, 5, 14, 0, tzinfo=timezone.utc)  # Saturday
    macro_robot = CryptoMacroRobot(cfg)
    m_vote = macro_robot.analyze(ctx)
    assert m_vote.available is True
    assets_used = set((m_vote.details or {}).get("assets", {}).keys())
    assert assets_used == {"ETH"}


def test_v6_sniper_70_gates_and_adaptive_auditor_weighting(tmp_path: Path) -> None:
    import numpy as np

    cfg = _make_test_config(tmp_path)
    cfg.auto_trade_min_confidence = 70.0
    cfg.min_sniper_robots = 3
    cfg.min_sniper_adx = 16.0
    cfg.adaptive_auditor_weighting = True

    provider = MarketDataProvider(cfg)
    ctx = provider.get_market_context(bars=120, offline_demo=True)

    # Create a clean trending bull series (high ADX, normal last candle -> no chasing spike)
    for tf in (cfg.primary_tf, cfg.trend_tf):
        df = ctx.candles[tf].copy()
        trend_prices = np.linspace(44000.0, 47600.0, len(df))
        df["open"] = trend_prices - 35.0
        df["close"] = trend_prices
        df["high"] = trend_prices + 55.0
        df["low"] = trend_prices - 55.0
        ctx.candles[tf] = df
    ctx.bid = 47600.0
    ctx.ask = 47630.0

    engine = ConsensusEngine(cfg)

    # Case 1: Only 2 robots agree BUY -> blocked by Sniper Quorum (< 3 robots)
    two_votes = [
        RobotVote("technical", "Tech", Direction.BUY, 0.80, 0.08, 0.12, 80.0, 0.72, True, False, "", "Bull"),
        RobotVote("neural_network", "AI", Direction.BUY, 0.78, 0.10, 0.12, 78.0, 0.68, True, False, "", "AI Buy"),
    ]
    s_quorum = engine.aggregate(ctx, two_votes)
    assert s_quorum.decision == Direction.BUY
    assert s_quorum.auto_trade_allowed is False
    assert "Sniper Quorum" in s_quorum.blocked_reason

    # Case 2: 3 robots agree BUY (>= 70%) + clean trend + Auditor live boost -> auto_trade_allowed = True!
    three_votes = [
        RobotVote("technical", "Tech", Direction.BUY, 0.82, 0.08, 0.10, 82.0, 0.75, True, False, "", "Bull"),
        RobotVote("neural_network", "AI", Direction.BUY, 0.78, 0.10, 0.12, 78.0, 0.68, True, False, "", "AI Buy"),
        RobotVote("sr_price_action", "S/R", Direction.BUY, 0.84, 0.06, 0.10, 84.0, 0.85, True, False, "", "Breakout"),
        RobotVote(
            "performance_auditor",
            "Audit",
            Direction.WAIT,
            0.08,
            0.08,
            0.84,
            84.0,
            0.0,
            True,
            False,
            "",
            "Live audit",
            details={
                "evaluated_signals": 25,
                "per_robot": {
                    "neural_network": {"hits": 18, "total": 20, "accuracy_pct": 90.0},
                    "technical": {"hits": 14, "total": 20, "accuracy_pct": 70.0},
                },
            },
        ),
    ]
    s_ok = engine.aggregate(ctx, three_votes)
    assert s_ok.decision == Direction.BUY
    assert s_ok.final_confidence >= 70.0
    assert s_ok.auto_trade_allowed is True

    # Case 3: Anti-Chasing blocks entry right after a giant > 2.4x ATR exhaustion candle
    df_spike = ctx.candles[cfg.primary_tf].copy()
    df_spike.iloc[-2, df_spike.columns.get_loc("open")] = 47200.0
    df_spike.iloc[-2, df_spike.columns.get_loc("low")] = 47180.0
    df_spike.iloc[-2, df_spike.columns.get_loc("high")] = 48150.0
    df_spike.iloc[-2, df_spike.columns.get_loc("close")] = 48100.0
    ctx.candles[cfg.primary_tf] = df_spike
    s_chase = engine.aggregate(ctx, three_votes)
    assert s_chase.auto_trade_allowed is False
    assert "Anti-Chasing" in s_chase.blocked_reason

    # Case 4: Realistic live VPS probabilities (Tech 62%, AI 48%, Vol 59% BUY while 5 event robots WAIT with |score|=0.20..0.28)
    # Must cleanly cross >= 70% Sniper threshold instead of being mathematically trapped at 63%!
    ctx.candles[cfg.primary_tf] = ctx.candles[cfg.trend_tf].copy()
    realistic_3_buy = [
        RobotVote("technical", "Tech", Direction.BUY, 0.62, 0.06, 0.32, 62.0, 0.58, True, False, "", "Bull MTF"),
        RobotVote("neural_network", "AI", Direction.BUY, 0.48, 0.18, 0.34, 72.0, 0.44, True, False, "", "AI Buy"),
        RobotVote("volatility_247", "Vol", Direction.BUY, 0.59, 0.08, 0.33, 59.0, 0.52, True, False, "", "Impulse"),
        RobotVote("sr_price_action", "S/R", Direction.WAIT, 0.08, 0.08, 0.84, 84.0, 0.0, True, False, "", "Mid range"),
        RobotVote("smc_liquidity", "SMC", Direction.WAIT, 0.10, 0.16, 0.74, 74.0, -0.18, True, False, "", "Mild"),
        RobotVote("derivatives", "Deriv", Direction.WAIT, 0.25, 0.13, 0.62, 62.0, 0.22, True, False, "", "Healthy"),
        RobotVote("crypto_macro", "Macro", Direction.WAIT, 0.12, 0.20, 0.68, 68.0, -0.20, True, False, "", "Flat"),
        RobotVote("sentiment_fng", "Sent", Direction.WAIT, 0.28, 0.13, 0.59, 59.0, 0.25, True, False, "", "F&G"),
    ]
    s_real = engine.aggregate(ctx, realistic_3_buy)
    assert s_real.decision == Direction.BUY
    assert s_real.final_confidence >= 70.0
    assert s_real.auto_trade_allowed is True

    # Case 5: V6.2 Balanced Sniper 60%+ defaults (2 aligned core robots >= 60%, zero core opposition)
    cfg_60 = _make_test_config(tmp_path)
    cfg_60.auto_trade_min_confidence = 60.0
    cfg_60.min_sniper_robots = 2
    cfg_60.min_sniper_adx = 14.0
    eng_60 = ConsensusEngine(cfg_60)

    # 1 lone robot (Sentiment only) must still be blocked
    lone_vote = [
        RobotVote("sentiment_fng", "Sent", Direction.BUY, 0.72, 0.10, 0.18, 72.0, 0.65, True, False, "", "News"),
        RobotVote("technical", "Tech", Direction.WAIT, 0.12, 0.12, 0.76, 76.0, 0.0, True, False, "", "Flat"),
    ]
    s_lone = eng_60.aggregate(ctx, lone_vote)
    assert s_lone.auto_trade_allowed is False

    # 2 aligned core robots (Tech + AI BUY, event robots WAIT) cleanly pass >= 60% and enter!
    two_core_buy = [
        RobotVote("technical", "Tech", Direction.BUY, 0.65, 0.07, 0.28, 65.0, 0.60, True, False, "", "Bull MTF"),
        RobotVote("neural_network", "AI", Direction.BUY, 0.54, 0.14, 0.32, 70.0, 0.48, True, False, "", "AI Buy"),
        RobotVote("sr_price_action", "S/R", Direction.WAIT, 0.08, 0.08, 0.84, 84.0, 0.0, True, False, "", "Mid"),
        RobotVote("derivatives", "Deriv", Direction.WAIT, 0.20, 0.15, 0.65, 65.0, 0.15, True, False, "", "Neutral"),
    ]
    s_two_ok = eng_60.aggregate(ctx, two_core_buy)
    assert s_two_ok.decision == Direction.BUY
    assert s_two_ok.final_confidence >= 60.0
    assert s_two_ok.auto_trade_allowed is True

    # 2 robots BUY while core Technical actively SELLs -> still blocked by Sniper Core Guard
    core_opposed = [
        RobotVote("sentiment_fng", "Sent", Direction.BUY, 0.80, 0.08, 0.12, 80.0, 0.75, True, False, "", "News"),
        RobotVote("volatility_247", "Vol", Direction.BUY, 0.80, 0.08, 0.12, 80.0, 0.75, True, False, "", "Impulse"),
        RobotVote("technical", "Tech", Direction.SELL, 0.08, 0.62, 0.30, 62.0, -0.50, True, False, "", "Bear"),
    ]
    s_opp = eng_60.aggregate(ctx, core_opposed)
    assert s_opp.auto_trade_allowed is False


def test_commander_mode_discussion_and_manual_entry_control(tmp_path: Path) -> None:
    from integrations.telegram_bot import TelegramBotController

    cfg = _make_test_config(tmp_path)
    cfg.entry_control_mode = "commander"
    cfg.telegram_enabled = True
    cfg.telegram_bot_token = "123:CMD"
    cfg.telegram_chat_id = "999888777"

    orch = BitcoinTradingOrchestrator(cfg)
    sent_calls = []

    class _DummyResp:
        status_code = 200

        def json(self):
            return {"ok": True, "result": True}

    def _fake_post(url, json=None, timeout=10):
        sent_calls.append((url, json))
        return _DummyResp()

    bot = TelegramBotController(cfg, orch, offline_demo=True, http_post=_fake_post)
    orch._tg_bot = bot
    orch.run_single_scan(offline_demo=True, notify=False)

    # 1. Natural chat Q&A (no leading slash) must respond with 9-robot explanation & triggers
    assert bot.handle_update({"message": {"chat": {"id": 999888777}, "text": "kenapa belum entry dan kapan waktunya?"}}) is True
    last_reply = sent_calls[-1][1]["text"]
    assert "RUANG DISKUSI" in last_reply
    assert "Kubu BUY" in last_reply and "Kubu SELL" in last_reply

    # 2. Topic-specific chat query must explain Neural Network + Auditor
    assert bot.handle_update({"message": {"chat": {"id": 999888777}, "text": "ai bilang apa?"}}) is True
    assert "PENJELASAN SPESIALIS (AI)" in sent_calls[-1][1]["text"]

    # 3. Natural chat "gas buy" previews risk levels and asks confirmation (does NOT immediately fire)
    assert bot.handle_update({"message": {"chat": {"id": 999888777}, "text": "gas buy sekarang"}}) is True
    assert "KONFIRMASI PERINTAH ENTRY BUY" in sent_calls[-1][1]["text"]
    assert "exec_now:BUY" in str(sent_calls[-1][1]["reply_markup"])

    # 4. Clicking confirm execution generates fresh -CMD payload with manual_approved=1 & auto_trade_allowed=1
    assert bot.handle_update(
        {"callback_query": {"id": "cb1", "message": {"chat": {"id": 999888777}}, "data": "exec_now:BUY"}}
    ) is True
    mt5_payload = orch.store.get_latest_mt5_payload()
    assert mt5_payload is not None
    assert mt5_payload["signal_id"].endswith("-CMD")
    assert mt5_payload["decision"] == "BUY"
    assert mt5_payload["manual_approved"] == 1
    assert mt5_payload["auto_trade_allowed"] == 1
    assert mt5_payload["sl"] < mt5_payload["entry"] < mt5_payload["tp2"]

    # 5. Closing command pushes CLOSE_ALL command payload to MT5 Bridge
    assert bot.handle_update(
        {"callback_query": {"id": "cb2", "message": {"chat": {"id": 999888777}}, "data": "exec_now:CLOSE_ALL"}}
    ) is True
    close_payload = orch.store.get_latest_mt5_payload()
    assert close_payload is not None
    assert close_payload["decision"] == "CLOSE_ALL"
    assert close_payload["manual_approved"] == 1

    # 6. Switching control mode via Telegram toggles cleanly between commander and auto
    assert bot.handle_update(
        {"callback_query": {"id": "cb3", "message": {"chat": {"id": 999888777}}, "data": "control:auto"}}
    ) is True
    assert orch.entry_control_mode == "auto"
