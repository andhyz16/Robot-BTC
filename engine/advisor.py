"""Interactive Multi-Robot Briefing & Natural-Language Discussion Engine (Commander Co-Pilot)."""

from __future__ import annotations

import html
from typing import Any, Dict, List, Optional, Tuple

from config import TradingConfig
from core.models import Direction, RobotVote, TradeSignal


class RobotAdvisor:
    """Synthesizes 9 Bitcoin robot votes into clear Indonesian explanations & Q&A responses."""

    def __init__(self, config: TradingConfig):
        self.config = config

    @staticmethod
    def _group_votes(signal: TradeSignal) -> Tuple[List[RobotVote], List[RobotVote], List[RobotVote]]:
        buys = [v for v in signal.votes if v.available and v.direction == Direction.BUY]
        sells = [v for v in signal.votes if v.available and v.direction == Direction.SELL]
        waits = [v for v in signal.votes if v.available and v.direction == Direction.WAIT]
        buys.sort(key=lambda v: v.confidence, reverse=True)
        sells.sort(key=lambda v: v.confidence, reverse=True)
        return buys, sells, waits

    @staticmethod
    def _explain_blocker_human(blocker: str, signal: TradeSignal) -> str:
        low = blocker.lower()
        rl = signal.risk_levels
        sup = f"${rl.support_level:,.0f}" if rl and rl.support_level > 0 else "Support terdekat"
        res = f"${rl.resistance_level:,.0f}" if rl and rl.resistance_level > 0 else "Resistance terdekat"

        if "mode commander" in low:
            return "Semua syarat robot sebenarnya SUDAH LOLOS — sistem sengaja menahan eksekusi untuk menunggu persetujuan Anda."
        if "pause" in low:
            return "Auto-Trade sedang di-PAUSE manual. Klik /resume untuk membuka kunci."
        if "ambang minimal" in low or "keyakinan" in low:
            return (
                f"Skor arah belum kompak (BUY {signal.buy_confidence:.1f}% vs SELL {signal.sell_confidence:.1f}%, "
                "masih banyak robot WAIT). Tunggu minimal 2 robot inti kompak searah."
            )
        if "quorum" in low:
            return "Baru sedikit robot yang berani masuk arah yang sama; risiko false breakout masih tinggi."
        if "core guard" in low:
            return "Robot Teknikal & Robot AI masih beda kubu (berlawanan arah), jadi rawan whipsaw."
        if "sideways" in low or "adx" in low:
            return (
                f"Pasar BTC sedang datar/squeeze sempit (ADX rendah). Paling sehat tunggu candle M15 "
                f"close tembus atas {res} (untuk BUY) atau tembus bawah {sup} (untuk SELL)."
            )
        if "trend guard" in low:
            return "Sinyal mencoba melawan tren utama M15/H1 yang masih kuat — rawan terseret arus utama."
        if "s/r guard" in low:
            return f"Harga persis mentok di tembok S/R ({sup} – {res}). Tunggu candle close breakout bersih dulu."
        if "anti-chasing" in low:
            return "Candle barusan melompat terlalu panjang (>2.4x ATR). Jangan dikejar di pucuk; tunggu pullback ringan."
        if "risk:reward" in low:
            return "Jarak SL terlalu lebar dibanding target TP2 (< 1:1.50). Tunggu harga mendekati area S/R lebih ideal."
        if "veto" in low or "blackout" in low or "spread" in low or "funding" in low:
            return f"Rem darurat risiko aktif: {blocker}."
        return blocker

    def _entry_timing_outlook(
        self,
        signal: TradeSignal,
        algo_ready: bool,
        algo_blockers: str,
    ) -> List[str]:
        rl = signal.risk_levels
        sup_txt = f"<code>${rl.support_level:,.0f}</code>" if rl and rl.support_level > 0 else "Support"
        res_txt = f"<code>${rl.resistance_level:,.0f}</code>" if rl and rl.resistance_level > 0 else "Resistance"
        atr_txt = f"<code>${rl.atr_value:,.0f}</code>" if rl and rl.atr_value > 0 else "-"

        lines: List[str] = []
        if algo_ready and signal.decision in (Direction.BUY, Direction.SELL):
            side = signal.decision.value
            lines.append(
                f"✅ <b>REKOMENDASI TIM: WAKTUNYA {side} SEKARANG!</b> "
                f"(Keyakinan <b>{signal.final_confidence:.1f}%</b>, lolos semua filter Sniper)"
            )
            if rl:
                lines.append(
                    f"🎯 Rencana Order: Entry <code>${rl.entry:,.2f}</code> | SL <code>${rl.stop_loss:,.2f}</code> "
                    f"| TP1 <code>${rl.tp1:,.2f}</code> | TP2 <code>${rl.tp2:,.2f}</code> (R:R <code>1:{rl.tp2_rr:.2f}</code>)"
                )
            lines.append("👇 Keputusan di tangan Anda: klik <b>Setuju Eksekusi</b> di bawah jika Anda oke dengan risikonya.")
            return lines

        if signal.decision in (Direction.BUY, Direction.SELL):
            lines.append(
                f"⏳ <b>SINYAL {signal.decision.value} MUNCUL ({signal.final_confidence:.1f}%), TAPI BELUM WAKTUNYA ENTRY PENUH.</b>"
            )
        else:
            lines.append(
                f"🟡 <b>BELUM WAKTUNYA ENTRY (PASAR MASIH NETRAL / KONSOLIDASI).</b>"
            )

        if algo_blockers:
            for b in [x.strip() for x in algo_blockers.split("|") if x.strip()]:
                lines.append(f"• 🚧 {html.escape(self._explain_blocker_human(b, signal))}")
        elif signal.blocked_reason:
            for b in [x.strip() for x in signal.blocked_reason.split("|") if x.strip()]:
                lines.append(f"• 🚧 {html.escape(self._explain_blocker_human(b, signal))}")

        lines.extend(
            [
                "",
                "🧭 <b>Pemicu Kapan Waktunya Entry Berikutnya:</b>",
                f"• 🟢 <b>Skenario BUY valid</b> jika candle M15 close kuat di atas {res_txt} atau pantulan bullish terkonfirmasi di {sup_txt}.",
                f"• 🔴 <b>Skenario SELL valid</b> jika candle M15 close jebol di bawah {sup_txt} atau rejection tajam di {res_txt}.",
                f"• ⚡ Volatilitas ATR saat ini: {atr_txt} | Spread: <code>${signal.spread_usd:.2f}</code>.",
            ]
        )
        return lines

    def build_discussion_briefing(
        self,
        signal: TradeSignal,
        control_mode: str = "commander",
        algo_ready: bool = False,
        algo_blockers: str = "",
        mt5_summary: Optional[Dict[str, Any]] = None,
    ) -> str:
        buys, sells, waits = self._group_votes(signal)
        mode_lbl = "👤 COMMANDER (Kontrol di Anda)" if control_mode == "commander" else "🤖 FULL AUTO"

        lines = [
            "💬 <b>RUANG DISKUSI &amp; PENJELASAN 9 ROBOT BTC</b>",
            "━━━━━━━━━━━━━━━━━━━━━━",
            f"🎛 Mode Kontrol : <b>{mode_lbl}</b>",
            f"💲 Harga Live BTC : <b>${signal.current_price:,.2f}</b> (TF <code>{signal.timeframe}</code>)",
            f"📊 Peta Suara : BUY <b>{signal.buy_confidence:.1f}%</b> | SELL <b>{signal.sell_confidence:.1f}%</b> | WAIT <b>{signal.neutral_confidence:.1f}%</b>",
        ]
        if mt5_summary and mt5_summary.get("connected"):
            cur = html.escape(str(mt5_summary.get("currency", "USC")))
            lines.append(
                f"💰 Saldo / Posisi : <code>{mt5_summary.get('balance', 0):,.2f} {cur}</code> "
                f"(Posisi aktif: <b>{mt5_summary.get('open_count', 0)}</b>)"
            )

        lines.append("")
        lines.extend(self._entry_timing_outlook(signal, algo_ready=algo_ready, algo_blockers=algo_blockers))

        lines.append("")
        lines.append(f"🟢 <b>Kubu BUY ({len(buys)} robot):</b>")
        if buys:
            for v in buys:
                lines.append(f"  • <b>{html.escape(v.display_name)}</b> ({v.confidence:.0f}%): {html.escape(v.summary)}")
        else:
            lines.append("  • <i>Belum ada robot yang berani vote BUY.</i>")

        lines.append(f"🔴 <b>Kubu SELL ({len(sells)} robot):</b>")
        if sells:
            for v in sells:
                lines.append(f"  • <b>{html.escape(v.display_name)}</b> ({v.confidence:.0f}%): {html.escape(v.summary)}")
        else:
            lines.append("  • <i>Belum ada robot yang berani vote SELL.</i>")

        lines.append(f"⚪ <b>Masih WAIT / Netral ({len(waits)} robot):</b>")
        for v in waits[:5]:
            lines.append(f"  • <b>{html.escape(v.display_name)}</b>: {html.escape(v.summary[:95])}")
        if len(waits) > 5:
            lines.append(f"  • <i>+{len(waits) - 5} robot lainnya masih netral.</i>")

        lines.extend(
            [
                "",
                "🗣 <i>Anda bisa balas chat langsung (tanpa /) seperti:</i>",
                "• <code>\"kenapa belum entry?\"</code> / <code>\"kapan waktunya entry?\"</code>",
                "• <code>\"ai bilang apa?\"</code> / <code>\"derivatif gimana?\"</code> / <code>\"support resistance?\"</code>",
                "• <code>\"gas buy\"</code> / <code>\"gas sell\"</code> / <code>\"tutup posisi\"</code>",
            ]
        )
        return "\n".join(lines)

    def _robot_deep_dive(self, topic: str, signal: TradeSignal) -> str:
        vote_map = {v.robot_name: v for v in signal.votes}
        lines = [f"🔎 <b>PENJELASAN SPESIALIS ({topic.upper()})</b>", "━━━━━━━━━━━━━━━━━━━━━━"]
        targets: List[str] = []
        if topic == "ai":
            targets = ["neural_network", "performance_auditor"]
        elif topic == "teknikal":
            targets = ["technical", "sr_price_action", "volatility_247"]
        elif topic == "smc":
            targets = ["smc_liquidity", "sr_price_action"]
        elif topic == "derivatif":
            targets = ["derivatives", "sentiment_fng"]
        elif topic == "makro":
            targets = ["crypto_macro", "sentiment_fng"]

        for key in targets:
            v = vote_map.get(key)
            if not v:
                continue
            ico = "🟢" if v.direction == Direction.BUY else ("🔴" if v.direction == Direction.SELL else "⚪")
            lines.append(f"{ico} <b>{html.escape(v.display_name)}</b> → <b>{v.direction.value} ({v.confidence:.0f}%)</b>")
            lines.append(f"   Alasan: {html.escape(v.summary)}")

        rl = signal.risk_levels
        if rl:
            lines.append(
                f"\n📐 Support: <code>${rl.support_level:,.0f}</code> | Resistance: <code>${rl.resistance_level:,.0f}</code> | ATR: <code>${rl.atr_value:,.0f}</code>"
            )
        return "\n".join(lines)

    def answer_user_message(
        self,
        text: str,
        signal: Optional[TradeSignal],
        control_mode: str = "commander",
        algo_ready: bool = False,
        algo_blockers: str = "",
        mt5_summary: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        q = text.strip().lower()

        # 1. Execution / Control intents (never auto-fire without button confirmation!)
        if any(p in q for p in ("tutup posisi", "close posisi", "cut profit", "cut loss", "exit semua", "close all")):
            return {"intent": "confirm_close", "reply_html": ""}
        if any(p in q for p in ("gas buy", "entry buy", "eksekusi buy", "ambil buy", "beli sekarang", "open buy")):
            return {"intent": "confirm_buy", "reply_html": ""}
        if any(p in q for p in ("gas sell", "entry sell", "eksekusi sell", "ambil sell", "jual sekarang", "open sell")):
            return {"intent": "confirm_sell", "reply_html": ""}
        if any(p in q for p in ("tahan dulu", "jangan entry", "tolak sinyal", "skip dulu")):
            return {"intent": "reject", "reply_html": ""}
        if any(p in q for p in ("mode commander", "kontrol saya", "persetujuan saya", "manual approve")):
            return {"intent": "mode_commander", "reply_html": ""}
        if any(p in q for p in ("mode auto", "full auto", "otomatis penuh")):
            return {"intent": "mode_auto", "reply_html": ""}
        if any(p in q for p in ("saldo", "equity", "posisi", "floating", "akun mt5")):
            return {"intent": "mt5", "reply_html": ""}
        if any(p in q for p in ("rekap", "profit hari ini", "hasil trade")):
            return {"intent": "rekap", "reply_html": ""}
        if any(p in q for p in ("scan ulang", "analisa ulang", "update pasar", "cek pasar")):
            return {"intent": "scan", "reply_html": ""}

        if signal is None:
            return {
                "intent": "scan",
                "reply_html": "🤖 Saya belum punya hasil scan terbaru — sebentar saya jalankan scan 9 robot sekarang...",
            }

        # 2. Topic-specific deep dives
        if any(k in q for k in ("ai", "neural", "auditor", "akurasi")):
            return {"intent": "deep_robot", "reply_html": self._robot_deep_dive("ai", signal)}
        if any(k in q for k in ("smc", "likuid", "fvg", "sweep", "order block")):
            return {"intent": "deep_robot", "reply_html": self._robot_deep_dive("smc", signal)}
        if any(k in q for k in ("funding", "derivatif", "open interest", "oi", "long short", "taker")):
            return {"intent": "deep_robot", "reply_html": self._robot_deep_dive("derivatif", signal)}
        if any(k in q for k in ("berita", "news", "makro", "eth", "fomc", "cpi", "fear", "greed")):
            return {"intent": "deep_robot", "reply_html": self._robot_deep_dive("makro", signal)}
        if any(k in q for k in ("support", "resistance", "s/r", "vwap", "rsi", "adx", "teknikal")):
            return {"intent": "deep_robot", "reply_html": self._robot_deep_dive("teknikal", signal)}

        # 3. Full briefing for timing / why / general discussion questions
        briefing = self.build_discussion_briefing(
            signal=signal,
            control_mode=control_mode,
            algo_ready=algo_ready,
            algo_blockers=algo_blockers,
            mt5_summary=mt5_summary,
        )
        return {"intent": "briefing", "reply_html": briefing}
