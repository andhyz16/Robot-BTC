"""Telegram Bot formatter and sender with anti-spam cooldown for Bitcoin (BTCUSD)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
import logging
from typing import Optional

import requests

from config import TradingConfig
from core.models import Direction, TradeSignal

logger = logging.getLogger(__name__)


def _confidence_bar(pct: float, width: int = 10) -> str:
    filled = int(round(max(0.0, min(100.0, pct)) / 100.0 * width))
    return "█" * filled + "░" * (width - filled)


class TelegramNotifier:
    """Formats multi-robot Bitcoin signals and delivers them to Telegram via Bot API."""

    def __init__(self, config: TradingConfig):
        self.config = config
        self._last_sent_time: Optional[datetime] = None
        self._last_sent_decision: Optional[Direction] = None
        self._last_sent_conf: float = 0.0

    def format_message(self, signal: TradeSignal) -> str:
        badge = {
            Direction.BUY: "🟢 <b>BUY / LONG BTC</b>",
            Direction.SELL: "🔴 <b>SELL / SHORT BTC</b>",
            Direction.WAIT: "🟡 <b>WAIT / PANTAU</b>",
        }[signal.decision]

        bar = _confidence_bar(signal.final_confidence)
        mt5_status = (
            "✅ <b>SIAP AUTO-TRADE MT5</b>"
            if signal.auto_trade_allowed
            else f"⏸ <b>AUTO-TRADE DITAHAN</b> ({html.escape(signal.blocked_reason or 'Konfirmasi belum cukup')})"
        )

        telemetry_bits = []
        if signal.funding_rate_pct is not None:
            telemetry_bits.append(f"Funding: <code>{signal.funding_rate_pct:+.4f}%</code>")
        if signal.fear_greed_index is not None:
            telemetry_bits.append(
                f"F&amp;G: <code>{signal.fear_greed_index}/100 ({html.escape(signal.fear_greed_label)})</code>"
            )
        telemetry_line = " | ".join(telemetry_bits) if telemetry_bits else "<i>Telemetry offline</i>"

        lines = [
            f"₿ <b>BITCOIN AI MULTI-ROBOT SIGNAL — {html.escape(signal.symbol)}</b>",
            "━━━━━━━━━━━━━━━━━━━━━━",
            f"📌 Keputusan : {badge}",
            f"🎯 Keyakinan : <b>{signal.final_confidence:.1f}%</b>  <code>[{bar}]</code>",
            f"📊 Probabilitas : BUY <b>{signal.buy_confidence:.1f}%</b> | SELL <b>{signal.sell_confidence:.1f}%</b> | WAIT <b>{signal.neutral_confidence:.1f}%</b>",
            f"⏱ Timeframe : <code>{signal.timeframe}</code> | Harga: <b>${signal.current_price:,.2f}</b>",
            f"📡 Kripto Pulse : {telemetry_line}",
            f"🤖 Status MT5 : {mt5_status}",
        ]

        rl = signal.risk_levels
        if rl and signal.decision in (Direction.BUY, Direction.SELL):
            lines.extend(
                [
                    "",
                    "💼 <b>LEVEL ENTRY, TP &amp; SL (BTCUSD)</b>",
                    f"• Entry : <code>${rl.entry:,.2f}</code>",
                    f"• Stop Loss (SL) : <code>${rl.stop_loss:,.2f}</code>  (Jarak ${rl.sl_distance:,.1f} / {rl.sl_pct:.2f}%)",
                    f"• Take Profit 1 : <code>${rl.tp1:,.2f}</code>  (R:R 1:{rl.tp1_rr:.2f})",
                    f"• Take Profit 2 : <code>${rl.tp2:,.2f}</code>  (R:R 1:{rl.tp2_rr:.2f})",
                    f"• Take Profit 3 : <code>${rl.tp3:,.2f}</code>  (R:R 1:{rl.tp3_rr:.2f})",
                    f"• Support / Resistance : <code>${rl.support_level:,.0f}</code> / <code>${rl.resistance_level:,.0f}</code> | ATR: <code>${rl.atr_value:,.0f}</code>",
                    f"• Skala Risiko Saran : <code>{int(rl.suggested_risk_scale * 100)}%</code>",
                ]
            )
        elif rl:
            lines.extend(
                [
                    "",
                    f"📐 Area Pantau : Support <code>${rl.support_level:,.0f}</code> | Resistance <code>${rl.resistance_level:,.0f}</code> | ATR <code>${rl.atr_value:,.0f}</code>",
                ]
            )

        lines.extend(["", f"🧠 <b>DETAIL ANALISA {len(signal.votes)} ROBOT BITCOIN</b>"])
        for v in signal.votes:
            if not v.available:
                lines.append(f"• {html.escape(v.display_name)}: <i>Offline/NA</i>")
                continue
            icon = "🟢" if v.direction == Direction.BUY else ("🔴" if v.direction == Direction.SELL else "⚪")
            lines.append(
                f"• {icon} <b>{html.escape(v.display_name)}</b>: {v.direction.value} "
                f"({v.confidence:.0f}%) — {html.escape(v.summary)}"
            )

        lines.extend(
            [
                "",
                f"🆔 <code>{signal.signal_id}</code> | Sumber: <i>{html.escape(signal.data_source)}</i>",
                "<i>Disclaimer: Analisa otomatis AI untuk aset kripto berisiko tinggi. Selalu uji di akun Demo MT5 terlebih dahulu.</i>",
            ]
        )
        return "\n".join(lines)

    def should_send(self, signal: TradeSignal, force: bool = False) -> bool:
        if force:
            return True
        if signal.decision == Direction.WAIT and not self.config.telegram_send_wait_signals:
            return False

        now = datetime.now(timezone.utc)
        if self._last_sent_time is None:
            return True

        elapsed = now - self._last_sent_time
        cooldown = timedelta(minutes=self.config.telegram_cooldown_minutes)
        if elapsed >= cooldown:
            return True
        if signal.decision != self._last_sent_decision:
            return True
        if signal.final_confidence - self._last_sent_conf >= 8.0:
            return True
        return False

    def send_signal(self, signal: TradeSignal, force: bool = False) -> bool:
        if not self.config.telegram_enabled:
            logger.debug("Telegram disabled in configuration; skipping delivery.")
            return False
        if not self.config.telegram_bot_token or not self.config.telegram_chat_id:
            logger.warning("Telegram enabled but TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID is empty.")
            return False
        if not self.should_send(signal, force=force):
            logger.info("Telegram cooldown active; skipping duplicate BTC alert.")
            return False

        text = self.format_message(signal)
        url = f"https://api.telegram.org/bot{self.config.telegram_bot_token}/sendMessage"
        payload = {
            "chat_id": self.config.telegram_chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
            "reply_markup": {
                "inline_keyboard": [
                    [
                        {"text": "🔍 Scan BTC", "callback_data": "cmd:scan"},
                        {"text": "⚡ Derivatif", "callback_data": "cmd:derivatives"},
                        {"text": "📋 Menu", "callback_data": "cmd:menu"},
                    ]
                ]
            },
        }
        try:
            resp = requests.post(url, json=payload, timeout=10)
            if resp.status_code == 200:
                self._last_sent_time = datetime.now(timezone.utc)
                self._last_sent_decision = signal.decision
                self._last_sent_conf = signal.final_confidence
                logger.info("Sent BTC signal %s to Telegram.", signal.signal_id)
                return True
            logger.error("Telegram API error %s: %s", resp.status_code, resp.text)
            return False
        except Exception as exc:
            logger.error("Failed sending Telegram message: %s", exc)
            return False
