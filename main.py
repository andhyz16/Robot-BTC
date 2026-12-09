"""Main Orchestrator & CLI for Bitcoin AI Multi-Robot Trading System (BTCUSD)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import logging
import sys
import threading
from typing import Any, Dict, List, Optional

import torch
import uvicorn

from ai.backtester import backtest_neural_network
from ai.trainer import train_bitcoin_neural_network
from config import TradingConfig, load_config
from core.data_provider import MarketDataProvider
from core.models import Direction, TradeSignal
from engine.advisor import RobotAdvisor
from engine.consensus import ConsensusEngine
from integrations.bridge_server import create_bridge_app
from integrations.signal_store import SignalStore
from integrations.telegram_bot import TelegramBotController
from integrations.telegram_notifier import TelegramNotifier
from robots.base import BaseRobot
from robots.crypto_macro_robot import CryptoMacroRobot
from robots.derivatives_robot import DerivativesRobot
from robots.neural_network_robot import NeuralNetworkRobot
from robots.performance_auditor_robot import PerformanceAuditorRobot
from robots.sentiment_fng_robot import SentimentFearGreedRobot
from robots.smc_robot import SMCLiquidityRobot
from robots.sr_price_action_robot import SRPriceActionRobot
from robots.technical_robot import TechnicalRobot
from robots.volatility_247_robot import Volatility247Robot

logger = logging.getLogger("bitcoin_ai")


def _configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


class BitcoinTradingOrchestrator:
    """Coordinates Bitcoin data fetching, 8 specialist robots, consensus, Telegram, UI, and MT5 bridge."""

    def __init__(self, config: TradingConfig):
        self.config = config
        self.data_provider = MarketDataProvider(config)
        self.robots: List[BaseRobot] = [
            TechnicalRobot(config),
            NeuralNetworkRobot(config),
            SRPriceActionRobot(config),
            SMCLiquidityRobot(config),
            DerivativesRobot(config),
            CryptoMacroRobot(config),
            SentimentFearGreedRobot(config),
            Volatility247Robot(config),
            PerformanceAuditorRobot(config),
        ]
        self.enabled_robots: Dict[str, bool] = {r.name: True for r in self.robots}
        self.consensus = ConsensusEngine(config)
        self.store = SignalStore(config)
        self.telegram = TelegramNotifier(config)

        self._scan_lock = threading.Lock()
        self.advisor = RobotAdvisor(config)
        mode_raw = getattr(config, "entry_control_mode", "commander").strip().lower()
        self.entry_control_mode: str = mode_raw if mode_raw in ("commander", "auto") else "commander"
        self.auto_trade_paused: bool = False
        self._in_btc_trade: bool = False
        self._last_notified_closed_ticket: int = 0
        self.last_signal: Optional[TradeSignal] = None
        self.last_context: Optional[Any] = None
        self.last_algo_ready: bool = False
        self.last_algo_blockers: str = ""
        self.pending_proposal_id: Optional[str] = None
        self.rejected_signal_ids: set[str] = set()
        self._tg_bot: Optional[Any] = None
        self._last_proposal_sent_at: Optional[datetime] = None
        self._last_proposal_decision: Optional[Direction] = None
        self.last_candles: List[Dict[str, Any]] = []
        self._train_state: Dict[str, Any] = {"running": False, "error": None, "last_result": None}

    def run_single_scan(
        self,
        offline_demo: bool = False,
        notify: bool = True,
        force_telegram: bool = False,
    ) -> TradeSignal:
        with self._scan_lock:
            context = self.data_provider.get_market_context(bars=400, offline_demo=offline_demo)
            self.last_context = context

            p_df = context.candles.get(context.primary_tf)
            if p_df is not None and not p_df.empty:
                tail = p_df.tail(60)
                self.last_candles = [
                    {
                        "time": idx.isoformat(),
                        "open": round(float(row["open"]), 2),
                        "high": round(float(row["high"]), 2),
                        "low": round(float(row["low"]), 2),
                        "close": round(float(row["close"]), 2),
                    }
                    for idx, row in tail.iterrows()
                ]

            votes = []
            for robot in self.robots:
                if not self.enabled_robots.get(robot.name, True):
                    continue
                try:
                    vote = robot.analyze(context)
                except Exception as exc:
                    logger.exception("Robot %s failed: %s", robot.name, exc)
                    vote = robot.build_vote(score=0.0, strength=0.2, available=False, summary=f"Error: {exc}")
                votes.append(vote)

            signal = self.consensus.aggregate(context, votes)
            self.last_algo_ready = bool(signal.auto_trade_allowed)
            self.last_algo_blockers = signal.blocked_reason
            signal.control_mode = self.entry_control_mode

            if self.auto_trade_paused:
                signal.auto_trade_allowed = False
                pause_note = "Auto-Trade di-PAUSE manual via Telegram"
                signal.blocked_reason = (
                    f"{pause_note} | {signal.blocked_reason}" if signal.blocked_reason else pause_note
                )
            elif self.entry_control_mode == "commander" and signal.auto_trade_allowed:
                signal.auto_trade_allowed = False
                cmd_note = "Mode Commander: Menunggu persetujuan & diskusi Anda di Telegram"
                signal.blocked_reason = (
                    f"{cmd_note} | {signal.blocked_reason}" if signal.blocked_reason else cmd_note
                )
                self.pending_proposal_id = signal.signal_id
            elif self.entry_control_mode == "auto":
                self.pending_proposal_id = None

            self.last_signal = signal
            self.store.save_signal(signal)

            if notify:
                if force_telegram:
                    self.telegram.send_signal(signal, force=True)
                elif self.config.telegram_mute_while_in_trade:
                    pos_state = (
                        {"connected": False, "open_btc_count": 0, "latest_closed_deal": None}
                        if offline_demo
                        else self.data_provider.get_btc_position_state()
                    )
                    open_cnt = int(pos_state.get("open_btc_count", 0))
                    if open_cnt > 0:
                        self._in_btc_trade = True
                        logger.info(
                            "Posisi BTC aktif di MT5 (%d posisi) — robot tetap analisa di background, notifikasi Telegram dijeda sampai TP/SL.",
                            open_cnt,
                        )
                    else:
                        if self._in_btc_trade:
                            # Position just closed (TP or SL)! Reset cooldown & announce outcome
                            self._in_btc_trade = False
                            self.telegram.reset_cooldown()
                            closed_deal = pos_state.get("latest_closed_deal")
                            if isinstance(closed_deal, dict):
                                c_ticket = int(closed_deal.get("ticket", 0))
                                if c_ticket > 0 and c_ticket != self._last_notified_closed_ticket:
                                    self._last_notified_closed_ticket = c_ticket
                                    self.telegram.send_trade_closed_notice(closed_deal, next_signal=signal)
                        if (
                            self.entry_control_mode == "commander"
                            and self.last_algo_ready
                            and not self.auto_trade_paused
                            and self._tg_bot is not None
                        ):
                            self._maybe_send_commander_proposal(signal)
                        else:
                            self.telegram.send_signal(signal, force=False)
                else:
                    if (
                        self.entry_control_mode == "commander"
                        and self.last_algo_ready
                        and not self.auto_trade_paused
                        and self._tg_bot is not None
                    ):
                        self._maybe_send_commander_proposal(signal)
                    else:
                        self.telegram.send_signal(signal, force=False)

            return signal

    def _maybe_send_commander_proposal(self, signal: TradeSignal) -> bool:
        if self._tg_bot is None:
            return False
        now = datetime.now(timezone.utc)
        if (
            self._last_proposal_sent_at is not None
            and self._last_proposal_decision == signal.decision
            and (now - self._last_proposal_sent_at).total_seconds() < 600
        ):
            return False
        sent = self._tg_bot.send_entry_proposal(signal)
        if sent:
            self._last_proposal_sent_at = now
            self._last_proposal_decision = signal.decision
        return bool(sent)

    def update_robots(self, items: List[Dict[str, Any]], offline_demo: bool = False) -> Dict[str, Any]:
        for item in items:
            name = str(item.get("name", ""))
            if name in self.enabled_robots:
                self.enabled_robots[name] = bool(item.get("enabled", True))
                w = float(item.get("weight", 0.1))
                self.config.robot_weights[name] = max(0.0, min(1.0, w))
        self.run_single_scan(offline_demo=offline_demo, notify=False)
        return self.get_dashboard_state()

    def _read_nn_metrics(self) -> Dict[str, Any]:
        if not self.config.nn_model_path.exists():
            return {}
        try:
            ckpt = torch.load(self.config.nn_model_path, map_location="cpu", weights_only=False)
            return ckpt.get("metrics", {})
        except Exception:
            return {}

    def set_trading_mode(self, mode: str, offline_demo: bool = False) -> Dict[str, Any]:
        applied = self.config.apply_trading_mode(mode)
        logger.info(
            "Switched BTC trading mode to %s (%s/%s/%s, scan=%ss, auto>=%.0f%%)",
            applied.upper(),
            self.config.primary_tf,
            self.config.trend_tf,
            self.config.confirm_tf,
            self.config.scan_interval_seconds,
            self.config.auto_trade_min_confidence,
        )
        self.run_single_scan(offline_demo=offline_demo, notify=False)
        return self.get_dashboard_state()

    def get_dashboard_state(self) -> Dict[str, Any]:
        sig_dict = self.last_signal.to_dict() if self.last_signal else self.store.get_latest_signal_dict()
        return {
            "trading_mode": self.config.trading_mode,
            "entry_control_mode": self.entry_control_mode,
            "timeframes": f"{self.config.primary_tf}/{self.config.trend_tf}/{self.config.confirm_tf}",
            "scan_interval_seconds": self.config.scan_interval_seconds,
            "auto_trade_min_confidence": self.config.auto_trade_min_confidence,
            "auto_trade_paused": self.auto_trade_paused,
            "signal": sig_dict,
            "candles": self.last_candles,
            "history": self.store.get_history(limit=12),
            "nn_ready": self.config.nn_model_path.exists(),
            "nn_metrics": self._read_nn_metrics(),
            "robot_configs": [
                {
                    "name": r.name,
                    "display_name": r.display_name,
                    "enabled": self.enabled_robots.get(r.name, True),
                    "weight": self.config.robot_weights.get(r.name, 0.1),
                }
                for r in self.robots
            ],
            "bridge_info": {
                "http_url": f"http://{self.config.bridge_host}:{self.config.bridge_port}/api/v1/signal/latest",
                "common_file": str(self.store.mt5_signal_file),
            },
        }

    def set_auto_trade_paused(self, paused: bool) -> Dict[str, Any]:
        self.auto_trade_paused = bool(paused)
        if self.last_signal is not None:
            if self.auto_trade_paused:
                self.last_signal.auto_trade_allowed = False
                pause_note = "Auto-Trade di-PAUSE manual via Telegram"
                if pause_note not in self.last_signal.blocked_reason:
                    self.last_signal.blocked_reason = (
                        f"{pause_note} | {self.last_signal.blocked_reason}"
                        if self.last_signal.blocked_reason
                        else pause_note
                    )
            else:
                self.last_signal.blocked_reason = self.last_signal.blocked_reason.replace(
                    "Auto-Trade di-PAUSE manual via Telegram | ", ""
                ).replace("Auto-Trade di-PAUSE manual via Telegram", "")
            self.store.save_signal(self.last_signal)
        return {"auto_trade_paused": self.auto_trade_paused}

    def toggle_robot(self, robot_name: str) -> Dict[str, Any]:
        if robot_name in self.enabled_robots:
            currently_on = [k for k, v in self.enabled_robots.items() if v]
            if self.enabled_robots[robot_name] and len(currently_on) <= 1:
                return {"toggled": False, "enabled": True}
            self.enabled_robots[robot_name] = not self.enabled_robots[robot_name]
            return {"toggled": True, "enabled": self.enabled_robots[robot_name]}
        return {"toggled": False}

    def _ensure_fresh_context(self, offline_demo: bool = False):
        if self.last_context is None:
            self.run_single_scan(offline_demo=offline_demo, notify=False)
        else:
            age = (datetime.now(timezone.utc) - self.last_context.timestamp_utc).total_seconds()
            if age > 180:
                self.run_single_scan(offline_demo=offline_demo, notify=False)
        return self.last_context

    def set_entry_control_mode(self, mode: str) -> Dict[str, Any]:
        m = mode.strip().lower()
        target = "commander" if m not in ("auto", "commander") else m
        self.entry_control_mode = target
        self.config.entry_control_mode = target
        if self.last_signal is not None:
            self.last_signal.control_mode = target
            if target == "commander" and not self.last_signal.manual_approved:
                self.last_signal.auto_trade_allowed = False
            self.store.save_signal(self.last_signal)
        return {"entry_control_mode": self.entry_control_mode}

    def preview_order_levels(self, direction_str: str, offline_demo: bool = False) -> Dict[str, Any]:
        target_dir = Direction.BUY if direction_str.strip().upper() == "BUY" else Direction.SELL
        ctx = self._ensure_fresh_context(offline_demo=offline_demo)
        rl = self.consensus.risk_manager.compute_levels(ctx, target_dir)
        sig = self.last_signal
        return {
            "direction": target_dir.value,
            "symbol": ctx.symbol,
            "spread_usd": ctx.spread_usd,
            "risk_levels": rl,
            "signal_decision": sig.decision.value if sig else "WAIT",
            "signal_confidence": sig.final_confidence if sig else 0.0,
            "algo_ready": self.last_algo_ready,
            "algo_blockers": self.last_algo_blockers,
        }

    def approve_manual_entry(self, direction_str: Optional[str] = None, offline_demo: bool = False) -> TradeSignal:
        ctx = self._ensure_fresh_context(offline_demo=offline_demo)
        base = self.last_signal
        if direction_str and direction_str.strip().upper() in ("BUY", "SELL"):
            target_dir = Direction.BUY if direction_str.strip().upper() == "BUY" else Direction.SELL
        elif base is not None and base.decision in (Direction.BUY, Direction.SELL):
            target_dir = base.decision
        else:
            raise ValueError("Arah BUY/SELL belum dipilih dan sinyal saat ini masih WAIT.")

        rl = self.consensus.risk_manager.compute_levels(ctx, target_dir)
        if rl is None:
            raise ValueError("Gagal menghitung SL/TP ATR untuk order BTC.")

        now = datetime.now(timezone.utc)
        cmd_sig = TradeSignal(
            signal_id=f"{TradeSignal.new_id()}-CMD",
            timestamp_utc=now.isoformat(),
            epoch_utc=int(now.timestamp()),
            symbol=ctx.symbol,
            timeframe=ctx.primary_tf,
            decision=target_dir,
            buy_confidence=base.buy_confidence if base else 50.0,
            sell_confidence=base.sell_confidence if base else 50.0,
            neutral_confidence=base.neutral_confidence if base else 0.0,
            final_confidence=base.final_confidence if base else 60.0,
            composite_score=base.composite_score if base else (0.5 if target_dir == Direction.BUY else -0.5),
            auto_trade_allowed=True,
            blocked_reason="",
            data_source=ctx.data_source,
            current_price=ctx.mid_price,
            spread_usd=ctx.spread_usd,
            risk_levels=rl,
            votes=list(base.votes) if base else [],
            summary_text=f"[COMMANDER] Persetujuan langsung oleh User -> {target_dir.value} BTCUSD",
            funding_rate_pct=base.funding_rate_pct if base else None,
            fear_greed_index=base.fear_greed_index if base else None,
            fear_greed_label=base.fear_greed_label if base else "",
            manual_approved=True,
            control_mode=self.entry_control_mode,
        )
        self.pending_proposal_id = None
        self.last_signal = cmd_sig
        self.store.save_signal(cmd_sig)
        return cmd_sig

    def reject_pending_proposal(self, signal_id: Optional[str] = None) -> Dict[str, Any]:
        sid = signal_id or self.pending_proposal_id
        if sid:
            self.rejected_signal_ids.add(sid)
        self.pending_proposal_id = None
        if self.last_signal is not None:
            self.last_signal.auto_trade_allowed = False
            self.last_signal.manual_approved = False
            rej_note = "Ditolak oleh Commander via Telegram"
            if rej_note not in self.last_signal.blocked_reason:
                self.last_signal.blocked_reason = rej_note
            self.store.save_signal(self.last_signal)
        return {"rejected_signal_id": sid}

    def request_close_btc_positions(self) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        cmd_id = f"{TradeSignal.new_id()}-CLS"
        payload = {
            "signal_id": cmd_id,
            "timestamp_utc": now.isoformat(),
            "epoch_utc": int(now.timestamp()),
            "symbol": self.config.symbol,
            "timeframe": self.config.primary_tf,
            "decision": "CLOSE_ALL",
            "buy_confidence": 0.0,
            "sell_confidence": 0.0,
            "neutral_confidence": 100.0,
            "final_confidence": 100.0,
            "auto_trade_allowed": 1,
            "manual_approved": 1,
            "control_mode": self.entry_control_mode.upper(),
            "blocked_reason": "",
            "summary": "[COMMANDER] Perintah tutup posisi BTC aktif dari Telegram",
        }
        self.store.write_mt5_command(payload)
        return {"command_id": cmd_id, "decision": "CLOSE_ALL"}

    def on_mt5_execution(self, report: Dict[str, Any]) -> None:
        if self._tg_bot is not None:
            self._tg_bot.send_execution_receipt(report)

    def get_mt5_summary(self) -> Dict[str, Any]:
        return self.data_provider.get_mt5_account_summary()

    def get_mt5_recap(self) -> Dict[str, Any]:
        return self.data_provider.get_mt5_trade_recap()

    def get_derivatives_summary(self) -> Dict[str, Any]:
        deriv: Dict[str, Any] = {}
        fng: Dict[str, Any] = {}
        if self.last_signal is not None:
            for v in self.last_signal.votes:
                if v.robot_name == "derivatives" and v.details:
                    deriv = dict(v.details)
                elif v.robot_name == "sentiment_fng" and v.details:
                    fng = dict(v.details.get("fear_greed") or {})
        return {"derivatives": deriv, "fear_greed": fng}

    def get_news_summary(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"imminent_high_impact": [], "upcoming_6h": [], "top_headlines": []}
        if self.last_signal is not None:
            for v in self.last_signal.votes:
                if v.robot_name == "crypto_macro" and v.details:
                    out["imminent_high_impact"] = list(v.details.get("imminent_high_impact", []))
                    out["upcoming_6h"] = list(v.details.get("upcoming_6h", []))
                elif v.robot_name == "sentiment_fng" and v.details:
                    out["top_headlines"] = list(v.details.get("top_headlines", []))
        return out

    def get_audit_summary(self) -> Dict[str, Any]:
        if self.last_signal is not None:
            for v in self.last_signal.votes:
                if v.robot_name == "performance_auditor":
                    return dict(v.details or {})
        return {"evaluated_signals": 0, "per_robot": {}, "recommended_weights": {}}

    def start_async_training(
        self,
        offline_demo: bool = False,
        on_complete: Any = None,
    ) -> Dict[str, Any]:
        if self._train_state["running"]:
            return {"started": False, "message": "Training Neural Network BTC sedang berjalan..."}

        def _worker() -> None:
            self._train_state = {"running": True, "error": None, "last_result": None}
            try:
                res = self.train_model(bars=5000, epochs=28, offline_demo=offline_demo)
                self._train_state = {"running": False, "error": None, "last_result": res}
                self.run_single_scan(offline_demo=offline_demo, notify=False)
                if callable(on_complete):
                    on_complete(res, None)
            except Exception as exc:
                logger.exception("Async BTC training failed: %s", exc)
                self._train_state = {"running": False, "error": str(exc), "last_result": None}
                if callable(on_complete):
                    on_complete(None, str(exc))

        threading.Thread(target=_worker, daemon=True).start()
        return {"started": True, "message": "Training AI Ensemble BTC (PyTorch + GBDT) dimulai di background."}

    def send_latest_telegram(self) -> Dict[str, Any]:
        if self.last_signal is None:
            return {"sent": False, "message": "Belum ada sinyal BTC untuk dikirim."}
        if not self.config.telegram_enabled or not self.config.telegram_bot_token or not self.config.telegram_chat_id:
            return {
                "sent": False,
                "message": "Isi TELEGRAM_ENABLED=true, TELEGRAM_BOT_TOKEN, dan TELEGRAM_CHAT_ID di file .env terlebih dahulu.",
            }
        ok = self.telegram.send_signal(self.last_signal, force=True)
        return {"sent": ok, "message": "Terkirim ke Telegram" if ok else "Gagal menghubungi Telegram API"}

    def train_model(self, bars: int = 3000, epochs: int = 28, offline_demo: bool = False) -> dict:
        df, source = self.data_provider.fetch_training_history(
            timeframe=self.config.primary_tf,
            bars=bars,
            offline_demo=offline_demo,
        )
        logger.info("Training HybridBitcoinNet on %d bars (%s) from %s", len(df), self.config.primary_tf, source)
        metrics = train_bitcoin_neural_network(
            df=df,
            save_path=self.config.nn_model_path,
            seq_len=self.config.nn_sequence_length,
            epochs=epochs,
            device=self.config.nn_device,
            data_source=source,
            timeframe=self.config.primary_tf,
        )
        bt = backtest_neural_network(df=df, model_path=self.config.nn_model_path)
        return {"training": metrics, "backtest": bt}

    def run_backtest(self, bars: int = 3000, offline_demo: bool = False) -> dict:
        if not self.config.nn_model_path.exists():
            raise FileNotFoundError(
                f"Model belum ditemukan di {self.config.nn_model_path}. Jalankan 'python main.py train' terlebih dahulu."
            )
        df, source = self.data_provider.fetch_training_history(
            timeframe=self.config.primary_tf,
            bars=bars,
            offline_demo=offline_demo,
        )
        res = backtest_neural_network(df=df, model_path=self.config.nn_model_path)
        res["data_source"] = source
        return res

    def close(self) -> None:
        self.data_provider.shutdown()


def print_signal_report(signal: TradeSignal) -> None:
    sep = "=" * 76
    print(f"\n{sep}")
    print(f" BITCOIN AI MULTI-ROBOT REPORT | {signal.symbol} ({signal.timeframe}) | {signal.timestamp_utc}")
    print(sep)
    print(f" Keputusan     : {signal.decision.value}  (Keyakinan: {signal.final_confidence:.2f}%)")
    print(
        f" Probabilitas  : BUY {signal.buy_confidence:.1f}% | "
        f"SELL {signal.sell_confidence:.1f}% | WAIT {signal.neutral_confidence:.1f}%"
    )
    f_str = f"{signal.funding_rate_pct:+.4f}%" if signal.funding_rate_pct is not None else "N/A"
    fng_str = f"{signal.fear_greed_index}/100 ({signal.fear_greed_label})" if signal.fear_greed_index is not None else "N/A"
    print(f" Harga BTC     : ${signal.current_price:,.2f} | Spread: ${signal.spread_usd:.2f} | Sumber: {signal.data_source}")
    print(f" Kripto Pulse  : Funding {f_str} | Fear & Greed: {fng_str}")
    print(f" Auto-Trade MT5: {'YA (AKTIF)' if signal.auto_trade_allowed else 'TIDAK -> ' + signal.blocked_reason}")

    rl = signal.risk_levels
    if rl and signal.decision in (Direction.BUY, Direction.SELL):
        print("-" * 76)
        print(f" Entry         : ${rl.entry:,.2f}")
        print(f" Stop Loss     : ${rl.stop_loss:,.2f}  (Jarak ${rl.sl_distance:,.1f} / {rl.sl_pct:.2f}% | ATR ${rl.atr_value:,.1f})")
        print(f" Take Profit 1 : ${rl.tp1:,.2f}  (R:R 1:{rl.tp1_rr:.2f})")
        print(f" Take Profit 2 : ${rl.tp2:,.2f}  (R:R 1:{rl.tp2_rr:.2f})")
        print(f" Take Profit 3 : ${rl.tp3:,.2f}  (R:R 1:{rl.tp3_rr:.2f})")
        print(f" S/R & Catatan : S ${rl.support_level:,.0f} | R ${rl.resistance_level:,.0f} | Lot Scale {int(rl.suggested_risk_scale*100)}% | {rl.notes}")
    elif rl:
        print(f" Area Pantau   : Support ${rl.support_level:,.0f} | Resistance ${rl.resistance_level:,.0f} | ATR ${rl.atr_value:,.1f}")

    print("-" * 76)
    print(f" RINCIAN {len(signal.votes)} ROBOT ANALISA BITCOIN:")
    for v in signal.votes:
        status = f"{v.direction.value:4s} ({v.confidence:5.1f}%)" if v.available else "OFFLINE     "
        print(f"  - {v.display_name:28s}: {status} | {v.summary}")
    print(sep)
    print(f" MT5 JSON Sync : {signal.signal_id}\n")


def run_live_daemon(orchestrator: BitcoinTradingOrchestrator, offline_demo: bool = False) -> None:
    stop_event = threading.Event()

    def _scanner_loop() -> None:
        elapsed = 0
        while not stop_event.is_set():
            stop_event.wait(5)
            if stop_event.is_set():
                break
            elapsed += 5
            if elapsed < orchestrator.config.scan_interval_seconds:
                continue
            elapsed = 0
            try:
                sig = orchestrator.run_single_scan(offline_demo=offline_demo, notify=True)
                print_signal_report(sig)
            except Exception as exc:
                logger.exception("Error during periodic Bitcoin scan: %s", exc)

    tg_bot = TelegramBotController(
        config=orchestrator.config,
        orchestrator=orchestrator,
        offline_demo=offline_demo,
    )
    orchestrator._tg_bot = tg_bot

    try:
        first_sig = orchestrator.run_single_scan(offline_demo=offline_demo, notify=True)
        print_signal_report(first_sig)
    except Exception as exc:
        logger.exception("Initial BTC scan failed: %s", exc)

    worker = threading.Thread(target=_scanner_loop, daemon=True)
    worker.start()

    if tg_bot.start_background():
        logger.info("Bitcoin Telegram Interactive Bot AKTIF (kirim /menu di Telegram Anda)")

    app = create_bridge_app(
        config=orchestrator.config,
        store=orchestrator.store,
        scan_callback=lambda: orchestrator.run_single_scan(offline_demo=offline_demo, notify=True),
        dashboard_callback=orchestrator.get_dashboard_state,
        train_callback=lambda: orchestrator.start_async_training(offline_demo=offline_demo),
        train_status_callback=lambda: orchestrator._train_state,
        telegram_callback=orchestrator.send_latest_telegram,
        robot_update_callback=lambda items: orchestrator.update_robots(items, offline_demo=offline_demo),
        mode_update_callback=lambda mode: orchestrator.set_trading_mode(mode, offline_demo=offline_demo),
        execution_callback=orchestrator.on_mt5_execution,
    )
    url = f"http://{orchestrator.config.bridge_host}:{orchestrator.config.bridge_port}"
    logger.info("==============================================================")
    logger.info(" Bitcoin Agent Office Dashboard : %s/", url)
    logger.info(" MT5 HTTP Bridge Endpoint       : %s/api/v1/signal/latest", url)
    logger.info(" MT5 Common File Sync           : %s", orchestrator.store.mt5_signal_file)
    logger.info("==============================================================")
    try:
        uvicorn.run(
            app,
            host=orchestrator.config.bridge_host,
            port=orchestrator.config.bridge_port,
            log_level="warning",
        )
    finally:
        stop_event.set()
        tg_bot.stop()
        orchestrator.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bitcoin AI Multi-Robot Trading System (BTCUSD)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Jalankan 1 kali analisa penuh 8 robot Bitcoin")
    p_scan.add_argument("--offline", action="store_true", help="Gunakan data simulasi offline (tanpa MT5/internet)")
    p_scan.add_argument("--force-telegram", action="store_true", help="Kirim ke Telegram tanpa menunggu cooldown")
    p_scan.add_argument("--json", action="store_true", help="Tampilkan output dalam format JSON")

    p_train = sub.add_parser("train", help="Latih Neural Network PyTorch (HybridBitcoinNet + GBDT)")
    p_train.add_argument("--bars", type=int, default=3000, help="Jumlah bar historis untuk training")
    p_train.add_argument("--epochs", type=int, default=28, help="Jumlah epoch training")
    p_train.add_argument("--offline", action="store_true", help="Latih dengan data sintetis offline")

    p_bt = sub.add_parser("backtest", help="Uji performa model AI Ensemble pada data out-of-sample")
    p_bt.add_argument("--bars", type=int, default=3000, help="Jumlah bar historis")
    p_bt.add_argument("--offline", action="store_true", help="Gunakan data sintetis offline")

    p_run = sub.add_parser("run", help="Jalankan Bitcoin Agent Office (localhost:8788) + Scanner + Telegram + MT5 Bridge")
    p_run.add_argument("--offline", action="store_true", help="Mode simulasi offline")

    args = parser.parse_args(argv)
    config = load_config()
    _configure_logging(config.log_level)
    orchestrator = BitcoinTradingOrchestrator(config)

    try:
        if args.command == "scan":
            sig = orchestrator.run_single_scan(
                offline_demo=args.offline,
                notify=True,
                force_telegram=args.force_telegram,
            )
            if args.json:
                print(json.dumps(sig.to_dict(), indent=2, ensure_ascii=False))
            else:
                print_signal_report(sig)
            return 0

        if args.command == "train":
            result = orchestrator.train_model(
                bars=args.bars,
                epochs=args.epochs,
                offline_demo=args.offline,
            )
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0

        if args.command == "backtest":
            result = orchestrator.run_backtest(bars=args.bars, offline_demo=args.offline)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0

        if args.command == "run":
            run_live_daemon(orchestrator, offline_demo=args.offline)
            return 0
    finally:
        orchestrator.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
