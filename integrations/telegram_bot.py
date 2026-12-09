"""Interactive Telegram Bot Controller for Bitcoin AI Multi-Robot Trading System."""

from __future__ import annotations

import html
import logging
import threading
import time
from typing import Any, Callable, Dict, List, Optional

import requests

from config import TradingConfig

logger = logging.getLogger(__name__)


TELEGRAM_MENU_COMMANDS = [
    {"command": "menu", "description": "Buka menu kontrol Bitcoin AI"},
    {"command": "diskusi", "description": "Diskusi & penjelasan 9 robot kapan entry"},
    {"command": "decide", "description": "Panel putuskan Entry BUY/SELL atau Tutup"},
    {"command": "control", "description": "Ganti kontrol Commander (Anda) vs Full Auto"},
    {"command": "scan", "description": "Analisa pasar BTCUSD sekarang"},
    {"command": "status", "description": "Ringkasan status sistem & AI BTC"},
    {"command": "derivatives", "description": "Cek Funding Rate, OI, L/S & Fear/Greed"},
    {"command": "mt5", "description": "Saldo, equity & posisi terbuka MT5"},
    {"command": "rekap", "description": "Rekap profit hari ini & 7 hari"},
    {"command": "news", "description": "Jadwal macro USD & berita kripto"},
    {"command": "audit", "description": "Audit akurasi & ranking 9 robot"},
    {"command": "robots", "description": "Atur aktif/nonaktif tiap robot"},
    {"command": "mode", "description": "Ganti mode Scalping / Intraday / Swing"},
    {"command": "pause", "description": "Rem darurat: jeda Auto-Trade MT5"},
    {"command": "resume", "description": "Aktifkan kembali Auto-Trade MT5"},
    {"command": "train", "description": "Latih ulang AI Ensemble BTC (PyTorch+GBDT)"},
]


class TelegramBotController:
    """Long-polling Telegram controller restricted strictly to the authorized TELEGRAM_CHAT_ID."""

    def __init__(
        self,
        config: TradingConfig,
        orchestrator: Any,
        offline_demo: bool = False,
        http_post: Optional[Callable[..., Any]] = None,
        http_get: Optional[Callable[..., Any]] = None,
    ):
        self.config = config
        self.orchestrator = orchestrator
        self.offline_demo = offline_demo
        self._post = http_post or requests.post
        self._get = http_get or requests.get
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._offset: int = 0
        self._base_url = f"https://api.telegram.org/bot{config.telegram_bot_token}"

    @property
    def enabled(self) -> bool:
        return bool(
            self.config.telegram_enabled
            and self.config.telegram_bot_token
            and self.config.telegram_chat_id
        )

    def _is_authorized(self, chat_id: Any) -> bool:
        return str(chat_id).strip() == str(self.config.telegram_chat_id).strip()

    def _api_call(self, method: str, payload: Dict[str, Any], timeout: int = 12) -> Optional[Dict[str, Any]]:
        try:
            resp = self._post(f"{self._base_url}/{method}", json=payload, timeout=timeout)
            if getattr(resp, "status_code", 0) == 200:
                return resp.json()
            logger.warning("Telegram %s returned %s", method, getattr(resp, "status_code", "?"))
        except Exception as exc:
            logger.debug("Telegram API %s error: %s", method, exc)
        return None

    def register_menu_commands(self) -> bool:
        res = self._api_call("setMyCommands", {"commands": TELEGRAM_MENU_COMMANDS})
        if res and res.get("ok"):
            logger.info("Registered %d Bitcoin AI commands into Telegram Menu.", len(TELEGRAM_MENU_COMMANDS))
            return True
        return False

    def build_main_keyboard(self) -> Dict[str, Any]:
        paused = getattr(self.orchestrator, "auto_trade_paused", False)
        ctrl_mode = getattr(self.orchestrator, "entry_control_mode", "commander")
        next_mode_map = {
            "scalping": ("📊 Mode Intraday (M15)", "mode:intraday"),
            "intraday": ("🌊 Mode Swing (H1)", "mode:swing"),
            "swing": ("⚡ Mode Scalping (M5)", "mode:scalping"),
        }
        m_label, m_cb = next_mode_map.get(self.config.trading_mode, ("⚡ Mode Scalping (M5)", "mode:scalping"))
        ctrl_btn = (
            {"text": "👤 Kontrol: COMMANDER", "callback_data": "control:auto"}
            if ctrl_mode == "commander"
            else {"text": "🤖 Kontrol: FULL AUTO", "callback_data": "control:commander"}
        )
        pause_btn = (
            {"text": "▶️ Aktifkan Auto-Trade", "callback_data": "cmd:resume"}
            if paused
            else {"text": "⏸ Pause Auto-Trade", "callback_data": "cmd:pause"}
        )
        return {
            "inline_keyboard": [
                [
                    {"text": "💬 Diskusi 9 Robot", "callback_data": "cmd:diskusi"},
                    {"text": "🎯 Putuskan Entry", "callback_data": "cmd:decide"},
                ],
                [
                    {"text": "🔍 Scan BTC", "callback_data": "cmd:scan"},
                    {"text": "💰 Saldo MT5", "callback_data": "cmd:mt5"},
                ],
                [
                    ctrl_btn,
                    {"text": "⚡ Derivatif & F&G", "callback_data": "cmd:derivatives"},
                ],
                [
                    {"text": "📊 Status Sistem", "callback_data": "cmd:status"},
                    {"text": "📈 Rekap Profit", "callback_data": "cmd:rekap"},
                ],
                [
                    {"text": "📰 Macro & News", "callback_data": "cmd:news"},
                    {"text": "🏅 Audit Robot", "callback_data": "cmd:audit"},
                ],
                [
                    {"text": "🤖 Atur Robot", "callback_data": "cmd:robots"},
                    {"text": "🧠 Train AI BTC", "callback_data": "cmd:train"},
                ],
                [
                    {"text": m_label, "callback_data": m_cb},
                    pause_btn,
                ],
            ]
        }

    def build_robots_keyboard(self) -> Dict[str, Any]:
        rows: List[List[Dict[str, str]]] = []
        for robot in self.orchestrator.robots:
            is_on = self.orchestrator.enabled_robots.get(robot.name, True)
            icon = "✅" if is_on else "❌"
            w_pct = int(round(self.config.robot_weights.get(robot.name, 0.1) * 100))
            rows.append(
                [
                    {
                        "text": f"{icon} {robot.display_name} (Bobot {w_pct}%)",
                        "callback_data": f"toggle_robot:{robot.name}",
                    }
                ]
            )
        rows.append(
            [
                {"text": "🔍 Scan Ulang", "callback_data": "cmd:scan"},
                {"text": "⬅️ Menu Utama", "callback_data": "cmd:menu"},
            ]
        )
        return {"inline_keyboard": rows}

    def send_text(
        self,
        chat_id: Any,
        text: str,
        reply_markup: Optional[Dict[str, Any]] = None,
    ) -> bool:
        payload: Dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        res = self._api_call("sendMessage", payload)
        return bool(res and res.get("ok"))

    def _answer_callback(self, callback_id: str, text: str = "") -> None:
        self._api_call(
            "answerCallbackQuery",
            {"callback_query_id": callback_id, "text": text[:180], "show_alert": False},
        )

    def _cmd_menu(self, chat_id: Any) -> None:
        paused = getattr(self.orchestrator, "auto_trade_paused", False)
        ctrl_mode = getattr(self.orchestrator, "entry_control_mode", "commander")
        gate_txt = "⏸ <b>DIJEDA (PAUSE)</b>" if paused else "✅ <b>AKTIF</b>"
        ctrl_txt = (
            "👤 <b>COMMANDER (Persetujuan Anda)</b>"
            if ctrl_mode == "commander"
            else "🤖 <b>FULL AUTO</b>"
        )
        text = (
            "₿ <b>MENU KONTROL — BITCOIN AI TRADING AGENT</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🎛 Kontrol Entry : {ctrl_txt}\n"
            f"🤖 Mesin Analisa : {gate_txt}\n"
            f"📌 Simbol / Mode : <code>{html.escape(self.config.symbol)}</code> | "
            f"<b>{self.config.trading_mode.upper()}</b> ({self.config.primary_tf})\n\n"
            "💬 <i>Anda juga bisa langsung mengetik pertanyaan di chat ini (misal: \"kapan entry?\" atau \"kenapa belum entry?\").</i>"
        )
        self.send_text(chat_id, text, reply_markup=self.build_main_keyboard())

    def send_entry_proposal(self, signal: Any) -> bool:
        if not self.enabled:
            return False
        rl = signal.risk_levels
        side = signal.decision.value
        ico = "🟢" if side == "BUY" else "🔴"
        supporting = [
            f"{v.display_name} ({v.confidence:.0f}%)"
            for v in signal.votes
            if v.available and v.direction == signal.decision
        ]
        lines = [
            f"🎯 <b>PROPOSAL ENTRY {side} BTC — BUTUH PERSETUJUAN ANDA</b>",
            "━━━━━━━━━━━━━━━━━━━━━━",
            f"• Sinyal Tim : {ico} <b>{side}</b> | Keyakinan <b>{signal.final_confidence:.1f}%</b>",
            f"• Harga Live : <b>${signal.current_price:,.2f}</b> | Spread: <code>${signal.spread_usd:.2f}</code>",
        ]
        if rl:
            lines.extend(
                [
                    f"• Stop Loss : <code>${rl.stop_loss:,.2f}</code> (Jarak ${rl.sl_distance:,.0f})",
                    f"• Target TP1 / TP2 : <code>${rl.tp1:,.2f}</code> / <code>${rl.tp2:,.2f}</code> (R:R <code>1:{rl.tp2_rr:.2f}</code>)",
                ]
            )
        lines.append(f"• Pendukung : <i>{html.escape(', '.join(supporting) or '-')}</i>")
        lines.append("\n👇 <b>Keputusan di tangan Anda:</b>")
        kb = {
            "inline_keyboard": [
                [{"text": f"🚀 Setuju Eksekusi {side} Sekarang", "callback_data": f"confirm_exec:{side}"}],
                [
                    {"text": "💬 Diskusi 9 Robot", "callback_data": "cmd:diskusi"},
                    {"text": "⏭ Tolak / Tunggu Dulu", "callback_data": f"reject:{signal.signal_id}"},
                ],
                [{"text": "🤖 Ubah ke Full Auto", "callback_data": "control:auto"}],
            ]
        }
        return self.send_text(self.config.telegram_chat_id, "\n".join(lines), reply_markup=kb)

    def send_execution_receipt(self, report: Dict[str, Any]) -> bool:
        if not self.enabled:
            return False
        st = str(report.get("status", "")).upper()
        act = html.escape(str(report.get("action", "")))
        ticket = int(report.get("ticket", 0) or 0)
        vol = float(report.get("volume", 0.0) or 0.0)
        price = float(report.get("fill_price", 0.0) or 0.0)
        sl = float(report.get("sl", 0.0) or 0.0)
        tp = float(report.get("tp", 0.0) or 0.0)
        msg_raw = html.escape(str(report.get("message", "")))

        if st == "EXECUTED":
            text = (
                f"✅ <b>ORDER TEREKSEKUSI DI MT5 (#{ticket})</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                f"• Arah / Lot : <b>{act}</b> <code>{vol:.2f} lot</code>\n"
                f"• Harga Fill : <code>${price:,.2f}</code>\n"
                f"• SL / TP : <code>${sl:,.2f}</code> / <code>${tp:,.2f}</code>"
            )
        elif st == "CLOSED_BY_COMMANDER":
            text = (
                f"🛑 <b>POSISI BTC DITUTUP ATAS PERINTAH ANDA</b>\n"
                f"• Detail: <code>{msg_raw or 'OK'}</code>"
            )
        elif st == "FAILED":
            text = (
                f"⚠️ <b>ORDER MT5 GAGAL DIEKSEKUSI</b>\n"
                f"• Arah : <b>{act}</b>\n"
                f"• Alasan : <code>{msg_raw}</code>"
            )
        else:
            return False
        return self.send_text(self.config.telegram_chat_id, text, reply_markup=self.build_main_keyboard())

    def _cmd_diskusi(self, chat_id: Any) -> None:
        sig = getattr(self.orchestrator, "last_signal", None)
        if sig is None:
            sig = self.orchestrator.run_single_scan(offline_demo=self.offline_demo, notify=False)
        mt5_sum = self.orchestrator.get_mt5_summary()
        text = self.orchestrator.advisor.build_discussion_briefing(
            signal=sig,
            control_mode=getattr(self.orchestrator, "entry_control_mode", "commander"),
            algo_ready=getattr(self.orchestrator, "last_algo_ready", False),
            algo_blockers=getattr(self.orchestrator, "last_algo_blockers", ""),
            mt5_summary=mt5_sum,
        )
        kb = {
            "inline_keyboard": [
                [
                    {"text": "🔍 Scan Terbaru", "callback_data": "cmd:scan"},
                    {"text": "🎯 Putuskan Entry", "callback_data": "cmd:decide"},
                ],
                [
                    {"text": "🎛 Ganti Mode Kontrol", "callback_data": "control:toggle"},
                    {"text": "⬅️ Menu Utama", "callback_data": "cmd:menu"},
                ],
            ]
        }
        self.send_text(chat_id, text, reply_markup=kb)

    def _cmd_decide(self, chat_id: Any) -> None:
        sig = getattr(self.orchestrator, "last_signal", None)
        if sig is None:
            sig = self.orchestrator.run_single_scan(offline_demo=self.offline_demo, notify=False)
        mt5_sum = self.orchestrator.get_mt5_summary()
        open_cnt = int(mt5_sum.get("open_count", 0)) if mt5_sum.get("connected") else 0
        ctrl_mode = getattr(self.orchestrator, "entry_control_mode", "commander").upper()
        text = (
            "🎯 <b>PANEL KEPUTUSAN COMMANDER (MT5)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• Harga BTC Live : <b>${sig.current_price:,.2f}</b> (Spread <code>${sig.spread_usd:.2f}</code>)\n"
            f"• Analisa 9 Robot : <b>{sig.decision.value} ({sig.final_confidence:.1f}%)</b>\n"
            f"• Mode Kontrol : <code>{ctrl_mode}</code> | Posisi Aktif MT5: <b>{open_cnt}</b>\n\n"
            "Pilih tindakan (akan tampil preview SL/TP sebelum eksekusi):"
        )
        kb = {
            "inline_keyboard": [
                [
                    {"text": "🟢 Preview BUY BTC", "callback_data": "confirm_exec:BUY"},
                    {"text": "🔴 Preview SELL BTC", "callback_data": "confirm_exec:SELL"},
                ],
                [{"text": "🛑 Tutup Posisi BTC Aktif", "callback_data": "confirm_exec:CLOSE_ALL"}],
                [
                    {"text": "💬 Diskusi 9 Robot", "callback_data": "cmd:diskusi"},
                    {"text": "⬅️ Menu Utama", "callback_data": "cmd:menu"},
                ],
            ]
        }
        self.send_text(chat_id, text, reply_markup=kb)

    def _cmd_confirm_exec(self, chat_id: Any, action: str) -> None:
        act = action.strip().upper()
        if act == "CLOSE_ALL":
            mt5_sum = self.orchestrator.get_mt5_summary()
            open_cnt = int(mt5_sum.get("open_count", 0)) if mt5_sum.get("connected") else 0
            pnl = float(mt5_sum.get("floating_pnl", 0.0)) if mt5_sum.get("connected") else 0.0
            cur = html.escape(str(mt5_sum.get("currency", "USC")))
            text = (
                "🚨 <b>KONFIRMASI TUTUP POSISI BTC</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                f"• Posisi Terbuka : <b>{open_cnt}</b> | Floating P&amp;L: <b>{pnl:+,.2f} {cur}</b>\n"
                "Yakin kirim perintah tutup semua posisi BTC ke MT5 EA?"
            )
            kb = {
                "inline_keyboard": [
                    [{"text": "🚨 YA, TUTUP SEMUA POSISI BTC", "callback_data": "exec_now:CLOSE_ALL"}],
                    [{"text": "❌ Batal", "callback_data": "cmd:menu"}],
                ]
            }
            self.send_text(chat_id, text, reply_markup=kb)
            return

        prev = self.orchestrator.preview_order_levels(act, offline_demo=self.offline_demo)
        rl = prev["risk_levels"]
        note = ""
        if not prev["algo_ready"] or prev["signal_decision"] != act:
            reason = prev["algo_blockers"] or f"Tim robot masih {prev['signal_decision']}"
            note = f"\n⚠️ <b>Catatan Tim Robot:</b> <i>{html.escape(reason)}</i>\n"

        ico = "🟢" if act == "BUY" else "🔴"
        text = (
            f"{ico} <b>KONFIRMASI PERINTAH ENTRY {act} BTCUSD</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• Harga Entry Est. : <code>${rl.entry:,.2f}</code> (Spread <code>${prev['spread_usd']:.2f}</code>)\n"
            f"• Stop Loss (SL) : <code>${rl.stop_loss:,.2f}</code> (Jarak ${rl.sl_distance:,.1f} / {rl.sl_pct:.2f}%)\n"
            f"• TP1 / TP2 / TP3 : <code>${rl.tp1:,.2f}</code> / <code>${rl.tp2:,.2f}</code> / <code>${rl.tp3:,.2f}</code>\n"
            f"• R:R TP2 : <code>1:{rl.tp2_rr:.2f}</code> | Lot mengikuti setting Auto-Risk MT5 EA\n"
            f"{note}\n"
            f"Klik tombol hijau di bawah untuk mengirim perintah {act} ke MT5 sekarang:"
        )
        kb = {
            "inline_keyboard": [
                [{"text": f"🚀 YA, EKSEKUSI {act} KE MT5 SEKARANG", "callback_data": f"exec_now:{act}"}],
                [
                    {"text": "💬 Diskusi Dulu", "callback_data": "cmd:diskusi"},
                    {"text": "❌ Batal", "callback_data": "cmd:menu"},
                ],
            ]
        }
        self.send_text(chat_id, text, reply_markup=kb)

    def _cmd_exec_now(self, chat_id: Any, action: str) -> None:
        act = action.strip().upper()
        if act == "CLOSE_ALL":
            res = self.orchestrator.request_close_btc_positions()
            self.send_text(
                chat_id,
                f"🛑 <b>PERINTAH TUTUP POSISI DIKIRIM KE MT5 EA</b>\n"
                f"• Command ID : <code>{html.escape(res['command_id'])}</code>\n"
                "<i>MT5 EA mengecek setiap ~5 detik dan akan langsung menutup posisi BTC aktif.</i>",
                reply_markup=self.build_main_keyboard(),
            )
            return

        sig = self.orchestrator.approve_manual_entry(act, offline_demo=self.offline_demo)
        rl = sig.risk_levels
        sl_txt = f"${rl.stop_loss:,.2f}" if rl else "-"
        tp_txt = f"${rl.tp2:,.2f}" if rl else "-"
        self.send_text(
            chat_id,
            f"🚀 <b>PERINTAH {sig.decision.value} DISETUJUI COMMANDER!</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• Signal ID : <code>{sig.signal_id}</code>\n"
            f"• Entry / SL / TP2 : <code>${sig.current_price:,.2f}</code> / <code>{sl_txt}</code> / <code>{tp_txt}</code>\n"
            "<i>Sinyal sudah dikirim ke MT5 Bridge &amp; Common File. EA akan mengeksekusi dalam ~5 detik (jika spread &amp; posisi aman).</i>",
            reply_markup=self.build_main_keyboard(),
        )

    def _cmd_reject(self, chat_id: Any, signal_id: Optional[str] = None) -> None:
        self.orchestrator.reject_pending_proposal(signal_id)
        self.send_text(
            chat_id,
            "⏭ <b>Sinyal ditahan sesuai keputusan Anda.</b>\n"
            "MT5 tidak akan membuka posisi dari sinyal ini. Robot tetap memantau 24/7.",
            reply_markup=self.build_main_keyboard(),
        )

    def _cmd_control(self, chat_id: Any, target: Optional[str] = None) -> None:
        cur = getattr(self.orchestrator, "entry_control_mode", "commander")
        if not target or target == "toggle":
            next_mode = "auto" if cur == "commander" else "commander"
        else:
            next_mode = "auto" if target == "auto" else "commander"
        self.orchestrator.set_entry_control_mode(next_mode)
        if next_mode == "commander":
            text = (
                "👤 <b>MODE KONTROL ENTRY: COMMANDER (DI TANGAN ANDA)</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "• Robot tetap analisa &amp; diskusi 24/7.\n"
                "• Saat ada peluang kuat, robot akan melapor dulu ke Telegram.\n"
                "• <b>MT5 HANYA entry jika Anda klik Setuju.</b>"
            )
        else:
            text = (
                "🤖 <b>MODE KONTROL ENTRY: FULL AUTO</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "• MT5 EA akan mengeksekusi otomatis jika syarat Sniper &ge; 60% terpenuhi."
            )
        self.send_text(chat_id, text, reply_markup=self.build_main_keyboard())

    def _handle_natural_chat(self, chat_id: Any, text: str) -> None:
        sig = getattr(self.orchestrator, "last_signal", None)
        if sig is None:
            sig = self.orchestrator.run_single_scan(offline_demo=self.offline_demo, notify=False)
        mt5_sum = self.orchestrator.get_mt5_summary()
        ans = self.orchestrator.advisor.answer_user_message(
            text=text,
            signal=sig,
            control_mode=getattr(self.orchestrator, "entry_control_mode", "commander"),
            algo_ready=getattr(self.orchestrator, "last_algo_ready", False),
            algo_blockers=getattr(self.orchestrator, "last_algo_blockers", ""),
            mt5_summary=mt5_sum,
        )
        intent = ans.get("intent", "briefing")
        if intent == "confirm_buy":
            self._cmd_confirm_exec(chat_id, "BUY")
        elif intent == "confirm_sell":
            self._cmd_confirm_exec(chat_id, "SELL")
        elif intent == "confirm_close":
            self._cmd_confirm_exec(chat_id, "CLOSE_ALL")
        elif intent == "reject":
            self._cmd_reject(chat_id)
        elif intent == "mode_commander":
            self._cmd_control(chat_id, "commander")
        elif intent == "mode_auto":
            self._cmd_control(chat_id, "auto")
        elif intent == "mt5":
            self._cmd_mt5(chat_id)
        elif intent == "rekap":
            self._cmd_rekap(chat_id)
        elif intent == "scan":
            self._cmd_scan(chat_id)
        else:
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "🔍 Scan Terbaru", "callback_data": "cmd:scan"},
                        {"text": "🎯 Putuskan Entry", "callback_data": "cmd:decide"},
                    ],
                    [
                        {"text": "💬 Briefing Lengkap", "callback_data": "cmd:diskusi"},
                        {"text": "⬅️ Menu Utama", "callback_data": "cmd:menu"},
                    ],
                ]
            }
            self.send_text(chat_id, ans["reply_html"], reply_markup=kb)

    def _cmd_scan(self, chat_id: Any) -> None:
        self.send_text(chat_id, "🔍 <i>9 Robot Bitcoin sedang menganalisa BTCUSD, S/R, Funding Rate &amp; AI...</i>")
        signal = self.orchestrator.run_single_scan(offline_demo=self.offline_demo, notify=False)
        msg = self.orchestrator.telegram.format_message(signal)
        self.send_text(chat_id, msg, reply_markup=self.build_main_keyboard())

    def _cmd_derivatives(self, chat_id: Any) -> None:
        info = self.orchestrator.get_derivatives_summary()
        deriv = info.get("derivatives") or {}
        fng = info.get("fear_greed") or {}

        lines = [
            "⚡ <b>DERIVATIF PERPETUAL &amp; FEAR/GREED BTC</b>",
            "━━━━━━━━━━━━━━━━━━━━━━",
        ]
        if deriv.get("available"):
            lines.extend(
                [
                    f"• Funding Rate (8h) : <b>{deriv.get('funding_rate_pct', 0):+.4f}%</b> ({html.escape(str(deriv.get('funding_tag', '-')))})",
                    f"• Open Interest : <b>{deriv.get('open_interest_btc', 0):,.1f} BTC</b> (4h: <b>{deriv.get('oi_change_4h_pct', 0):+.2f}%</b>)",
                    f"• Rezim Price-OI : <code>{html.escape(str(deriv.get('oi_regime', '-')))}</code>",
                    f"• Taker Buy/Sell : <b>{deriv.get('taker_buy_sell_ratio', 1.0):.3f}</b>",
                    f"• Long/Short Ratio : <b>{deriv.get('long_short_ratio', 1.0):.3f}</b>",
                    f"• Basis Mark-Index : <code>{deriv.get('basis_pct', 0):+.4f}%</code>",
                ]
            )
        else:
            lines.append("• <i>Data Binance Futures sedang tidak tersedia.</i>")

        if fng:
            lines.extend(
                [
                    "",
                    "🌡 <b>CRYPTO FEAR &amp; GREED INDEX</b>",
                    f"• Skor : <b>{fng.get('value', '--')}/100</b> ({html.escape(str(fng.get('classification', '-')))})",
                    f"• Perubahan 7 Hari : <code>{int(fng.get('delta_7d', 0)):+d} poin</code>",
                ]
            )
        self.send_text(chat_id, "\n".join(lines), reply_markup=self.build_main_keyboard())

    def _cmd_status(self, chat_id: Any) -> None:
        dash = self.orchestrator.get_dashboard_state()
        sig = dash.get("signal") or {}
        nn = dash.get("nn_metrics") or {}
        paused = getattr(self.orchestrator, "auto_trade_paused", False)
        active_cnt = sum(1 for r in dash.get("robot_configs", []) if r.get("enabled"))
        total_cnt = len(dash.get("robot_configs", []))

        text = (
            "📊 <b>STATUS SISTEM BITCOIN AI</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• Harga BTC : <b>${float(sig.get('current_price', 0)):,.2f}</b> ({html.escape(str(sig.get('data_source', '--')))})\n"
            f"• Sinyal Terakhir : <b>{sig.get('decision', 'WAIT')}</b> ({sig.get('final_confidence', 0)}%)\n"
            f"• Auto-Trade MT5 : {'⏸ PAUSE MANUAL' if paused else ('✅ SIAP' if sig.get('auto_trade_allowed') else '⏳ MENUNGGU KONFIRMASI')}\n"
            f"• Robot Aktif : <b>{active_cnt}/{total_cnt}</b> robot\n"
            f"• AI Ensemble : {'✅ Aktif' if dash.get('nn_ready') else '⚠️ Belum Dilatih'} "
            f"(Dir-Acc: <b>{nn.get('directional_accuracy_pct', '--')}%</b>)\n"
            f"• Update Terakhir : <code>{html.escape(str(sig.get('timestamp_utc', '--'))[:19])} UTC</code>"
        )
        self.send_text(chat_id, text, reply_markup=self.build_main_keyboard())

    def _cmd_mt5(self, chat_id: Any) -> None:
        info = self.orchestrator.get_mt5_summary()
        if not info.get("connected"):
            self.send_text(
                chat_id,
                f"⚠️ <b>Info Akun MT5 Tidak Tersedia</b>\n{html.escape(str(info.get('reason', 'MT5 offline')))}",
                reply_markup=self.build_main_keyboard(),
            )
            return

        cur = html.escape(str(info.get("currency", "USD")))
        pnl = float(info.get("floating_pnl", 0.0))
        pnl_icon = "🟢" if pnl >= 0 else "🔴"
        lines = [
            "💰 <b>SALDO &amp; POSISI LIVE MT5</b>",
            "━━━━━━━━━━━━━━━━━━━━━━",
            f"• Akun / Server : <code>{info.get('login', '-')}</code> | <code>{html.escape(str(info.get('server', '-')))}</code>",
            f"• Balance : <b>{info['balance']:,.2f} {cur}</b>",
            f"• Equity : <b>{info['equity']:,.2f} {cur}</b>",
            f"• Free Margin : <code>{info['margin_free']:,.2f} {cur}</code>",
            f"• Floating P&amp;L : {pnl_icon} <b>{pnl:+,.2f} {cur}</b>",
            f"• Posisi Terbuka : <b>{info['open_count']}</b>",
        ]
        positions = info.get("positions", [])
        if positions:
            lines.append("\n📌 <b>DAFTAR POSISI AKTIF</b>")
            for p in positions[:8]:
                p_ico = "🟢" if p["profit"] >= 0 else "🔴"
                lines.append(
                    f"• {p_ico} <b>{p['type']} {p['symbol']}</b> {p['volume']} lot @ <code>{p['open_price']}</code>\n"
                    f"   SL: <code>{p['sl']}</code> | TP: <code>{p['tp']}</code> | P&amp;L: <b>{p['profit']:+.2f}</b> (#{p['ticket']})"
                )
        else:
            lines.append("\n<i>Tidak ada posisi terbuka di MT5.</i>")
        self.send_text(chat_id, "\n".join(lines), reply_markup=self.build_main_keyboard())

    def _cmd_rekap(self, chat_id: Any) -> None:
        recap = self.orchestrator.get_mt5_recap()
        if not recap.get("connected"):
            self.send_text(
                chat_id,
                f"⚠️ <b>Rekap MT5 Tidak Tersedia</b>\n{html.escape(str(recap.get('reason', 'MT5 offline')))}",
                reply_markup=self.build_main_keyboard(),
            )
            return
        cur = html.escape(str(recap.get("currency", "USD")))
        t, w = recap["today"], recap["last_7d"]
        at = recap.get("account_today")
        aw = recap.get("account_7d")
        t_ico = "🟢" if t["net_pnl"] >= 0 else "🔴"
        w_ico = "🟢" if w["net_pnl"] >= 0 else "🔴"
        text = (
            "📈 <b>REKAP PERFORMA KHUSUS BITCOIN (BTC)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🆔 Akun MT5 : <code>{recap.get('login', '-')}</code>\n\n"
            "📅 <b>Hari Ini (BTC Saja):</b>\n"
            f"• Total Trade : <b>{t['trades']}</b> (Win {t['wins']} / Loss {t['losses']})\n"
            f"• Win Rate : <b>{t['win_rate_pct']}%</b> | PF : <b>{t.get('profit_factor', 0)}</b>\n"
            f"• Net P&amp;L BTC : {t_ico} <b>{t['net_pnl']:+,.2f} {cur}</b>\n\n"
            "🗓 <b>7 Hari Terakhir (BTC Saja):</b>\n"
            f"• Total Trade : <b>{w['trades']}</b> (Win {w['wins']} / Loss {w['losses']})\n"
            f"• Win Rate : <b>{w['win_rate_pct']}%</b> | PF : <b>{w.get('profit_factor', 0)}</b>\n"
            f"• Net P&amp;L BTC : {w_ico} <b>{w['net_pnl']:+,.2f} {cur}</b>"
        )
        if at and aw:
            text += (
                "\n\n🏦 <i>Total Semua Pair Akun (termasuk Emas/lainnya):</i>\n"
                f"• Hari ini: <code>{at['trades']} trade ({at['net_pnl']:+,.2f} {cur})</code> | "
                f"7h: <code>{aw['trades']} trade ({aw['net_pnl']:+,.2f} {cur})</code>"
            )
        self.send_text(chat_id, text, reply_markup=self.build_main_keyboard())

    def _cmd_news(self, chat_id: Any) -> None:
        news = self.orchestrator.get_news_summary()
        imminent = news.get("imminent_high_impact", [])
        upcoming = news.get("upcoming_6h", [])
        headlines = news.get("top_headlines", [])

        lines = [
            "📰 <b>MACRO USD BLACKOUT &amp; BERITA BITCOIN</b>",
            "━━━━━━━━━━━━━━━━━━━━━━",
            f"• Status Blackout : {'🚨 <b>AKTIF (Auto-Trade Ditahan)</b>' if imminent else '✅ <b>AMAN</b>'}",
        ]
        if imminent:
            for ev in imminent[:3]:
                lines.append(f"   - {html.escape(str(ev.get('title')))} ({ev.get('minutes_to_event')}m)")
        if upcoming:
            lines.append("\n⏰ <b>Jadwal USD Kritis (6 Jam Ke Depan):</b>")
            for u in upcoming[:5]:
                lines.append(f"• {html.escape(str(u))}")
        if headlines:
            lines.append("\n🗞 <b>Headline Kripto Berdampak:</b>")
            for h in headlines[:4]:
                sc = float(h.get("score", 0.0))
                ico = "🟢" if sc > 0 else "🔴"
                lines.append(f"• {ico} {html.escape(str(h.get('title', '')))}")
        self.send_text(chat_id, "\n".join(lines), reply_markup=self.build_main_keyboard())

    def _cmd_audit(self, chat_id: Any) -> None:
        audit = self.orchestrator.get_audit_summary()
        eval_n = int(audit.get("evaluated_signals", 0))
        per_robot = audit.get("per_robot", {})
        rec_w = audit.get("recommended_weights", {})

        lines = [
            "🏅 <b>AUDIT PERFORMA &amp; RANKING ROBOT BITCOIN</b>",
            "━━━━━━━━━━━━━━━━━━━━━━",
            f"• Sinyal Dievaluasi (≥30m, ≥0.08%): <b>{eval_n}</b>",
        ]
        c_acc = audit.get("consensus_accuracy_pct")
        if c_acc is not None:
            lines.append(f"• Akurasi Konsensus BUY/SELL : <b>{c_acc}%</b>")
        if per_robot:
            lines.append("\n📊 <b>Ranking Akurasi Tiap Robot:</b>")
            ranked = sorted(per_robot.items(), key=lambda kv: kv[1]["accuracy_pct"], reverse=True)
            for idx, (rname, st) in enumerate(ranked, 1):
                rw = rec_w.get(rname)
                rw_str = f" | Saran bobot: {int(round(rw*100))}%" if rw is not None else ""
                lines.append(
                    f"{idx}. <b>{html.escape(rname)}</b>: <b>{st['accuracy_pct']}%</b> ({st['hits']}/{st['total']}){rw_str}"
                )
        else:
            lines.append("\n<i>Belum cukup sampel historis (≥30 menit). Biarkan sistem berjalan lalu cek /audit lagi.</i>")
        self.send_text(chat_id, "\n".join(lines), reply_markup=self.build_main_keyboard())

    def _cmd_robots(self, chat_id: Any) -> None:
        text = (
            "🤖 <b>KELOLA 9 ROBOT BITCOIN</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "Klik nama robot untuk <b>Aktifkan (✅)</b> atau <b>Nonaktifkan (❌)</b>:"
        )
        self.send_text(chat_id, text, reply_markup=self.build_robots_keyboard())

    def _cmd_mode(self, chat_id: Any, target_mode: Optional[str] = None) -> None:
        cycle = {"scalping": "intraday", "intraday": "swing", "swing": "scalping"}
        if target_mode is None:
            target_mode = cycle.get(self.config.trading_mode, "intraday")
        self.orchestrator.set_trading_mode(target_mode, offline_demo=self.offline_demo)
        cfg = self.config
        icon = {"scalping": "⚡", "intraday": "📊", "swing": "🌊"}.get(cfg.trading_mode, "📊")
        text = (
            f"{icon} <b>MODE TRADING BTC: {cfg.trading_mode.upper()}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• Timeframe : <code>{cfg.primary_tf} / {cfg.trend_tf} / {cfg.confirm_tf}</code>\n"
            f"• Interval Scan : <b>{cfg.scan_interval_seconds} detik</b>\n"
            f"• Ambang Auto-Trade : <b>≥ {cfg.auto_trade_min_confidence:.0f}%</b>\n"
            f"• Target R:R : TP1 <code>1:{cfg.tp1_rr}</code> | TP2 <code>1:{cfg.tp2_rr}</code> | TP3 <code>1:{cfg.tp3_rr}</code>"
        )
        self.send_text(chat_id, text, reply_markup=self.build_main_keyboard())

    def _cmd_pause(self, chat_id: Any, paused: bool) -> None:
        self.orchestrator.set_auto_trade_paused(paused)
        if paused:
            text = (
                "⏸ <b>AUTO-TRADE BTC MT5 DIJEDA (PAUSED)</b>\n"
                "EA MT5 tidak akan membuka posisi baru sampai Anda mengirim <code>/resume</code>."
            )
        else:
            text = (
                "▶️ <b>AUTO-TRADE BTC MT5 DIAKTIFKAN KEMBALI</b>\n"
                "EA MT5 kembali siap eksekusi saat syarat keyakinan &amp; filter risiko terpenuhi."
            )
        self.send_text(chat_id, text, reply_markup=self.build_main_keyboard())

    def _cmd_train(self, chat_id: Any) -> None:
        def _on_complete(result: Optional[Dict[str, Any]], err: Optional[str]) -> None:
            if err:
                self.send_text(chat_id, f"❌ <b>Training AI BTC Gagal:</b>\n<code>{html.escape(err)}</code>")
                return
            tr = (result or {}).get("training", {})
            bt = (result or {}).get("backtest", {})
            msg = (
                "✅ <b>TRAINING AI ENSEMBLE BITCOIN SELESAI!</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                f"• Sumber Data : <code>{html.escape(str(tr.get('data_source', '-')))}</code>\n"
                f"• Directional Acc : <b>{tr.get('directional_accuracy_pct', '--')}%</b>\n"
                f"• Blend Bobot : PyTorch {int(tr.get('blend_nn_weight', 0.5)*100)}% + GBDT {int(tr.get('blend_gbdt_weight', 0.5)*100)}%\n"
                f"• Backtest OOS : <b>{bt.get('total_trades', 0)} trade</b> | Win Rate <b>{bt.get('win_rate_pct', 0)}%</b> | "
                f"PF <b>{bt.get('profit_factor', 0)}</b> | Return <b>{bt.get('net_return_pct', 0):+.2f}%</b>"
            )
            self.send_text(chat_id, msg, reply_markup=self.build_main_keyboard())

        res = self.orchestrator.start_async_training(
            offline_demo=self.offline_demo,
            on_complete=_on_complete,
        )
        if res.get("started"):
            self.send_text(
                chat_id,
                "🧠 <b>Training AI Ensemble Bitcoin (PyTorch + GBDT) dimulai!</b>\n"
                "<i>Laporan hasil &amp; backtest otomatis dikirim setelah selesai.</i>",
            )
        else:
            self.send_text(chat_id, f"⏳ {html.escape(str(res.get('message', 'Sedang berjalan...')))}")

    def handle_command(self, chat_id: Any, command: str) -> None:
        raw_cmd = command.strip().split("@")[0]
        cmd = raw_cmd.lower()
        arg = raw_cmd.split(":", 1)[1] if ":" in raw_cmd else ""
        if cmd in ("/start", "/menu", "/help", "cmd:menu"):
            self._cmd_menu(chat_id)
        elif cmd in ("/diskusi", "/tanya", "/jelaskan", "cmd:diskusi"):
            self._cmd_diskusi(chat_id)
        elif cmd in ("/decide", "/entry", "cmd:decide"):
            self._cmd_decide(chat_id)
        elif cmd in ("/buy",):
            self._cmd_confirm_exec(chat_id, "BUY")
        elif cmd in ("/sell",):
            self._cmd_confirm_exec(chat_id, "SELL")
        elif cmd == "/control":
            self._cmd_control(chat_id, "toggle")
        elif cmd.startswith("control:"):
            self._cmd_control(chat_id, cmd.split(":", 1)[1])
        elif cmd.startswith("confirm_exec:"):
            self._cmd_confirm_exec(chat_id, cmd.split(":", 1)[1])
        elif cmd.startswith("exec_now:"):
            self._cmd_exec_now(chat_id, cmd.split(":", 1)[1])
        elif cmd.startswith("reject:"):
            self._cmd_reject(chat_id, arg)
        elif cmd in ("/scan", "cmd:scan"):
            self._cmd_scan(chat_id)
        elif cmd in ("/derivatives", "/funding", "/oi", "cmd:derivatives"):
            self._cmd_derivatives(chat_id)
        elif cmd in ("/status", "cmd:status"):
            self._cmd_status(chat_id)
        elif cmd in ("/mt5", "/saldo", "/positions", "cmd:mt5"):
            self._cmd_mt5(chat_id)
        elif cmd in ("/rekap", "/profit", "cmd:rekap"):
            self._cmd_rekap(chat_id)
        elif cmd in ("/news", "cmd:news"):
            self._cmd_news(chat_id)
        elif cmd in ("/audit", "cmd:audit"):
            self._cmd_audit(chat_id)
        elif cmd in ("/robots", "cmd:robots"):
            self._cmd_robots(chat_id)
        elif cmd == "/mode":
            self._cmd_mode(chat_id, target_mode=None)
        elif cmd.startswith("mode:"):
            self._cmd_mode(chat_id, target_mode=cmd.split(":", 1)[1])
        elif cmd in ("/pause", "cmd:pause"):
            self._cmd_pause(chat_id, paused=True)
        elif cmd in ("/resume", "cmd:resume"):
            self._cmd_pause(chat_id, paused=False)
        elif cmd in ("/train", "cmd:train"):
            self._cmd_train(chat_id)
        elif cmd.startswith("toggle_robot:"):
            robot_name = cmd.split(":", 1)[1]
            self.orchestrator.toggle_robot(robot_name)
            self._cmd_robots(chat_id)
        else:
            self._cmd_menu(chat_id)

    def handle_update(self, update: Dict[str, Any]) -> bool:
        if "callback_query" in update:
            cb = update["callback_query"]
            chat_id = cb.get("message", {}).get("chat", {}).get("id")
            cb_id = cb.get("id", "")
            data = str(cb.get("data", ""))
            if not self._is_authorized(chat_id):
                logger.warning("Ignored unauthorized Telegram callback from chat_id=%s", chat_id)
                return False
            if cb_id:
                self._answer_callback(cb_id, "Diproses...")
            self.handle_command(chat_id, data)
            return True

        if "message" in update:
            msg = update["message"]
            chat_id = msg.get("chat", {}).get("id")
            text = str(msg.get("text", "")).strip()
            if not text:
                return False
            if not self._is_authorized(chat_id):
                logger.warning("Ignored unauthorized Telegram message from chat_id=%s", chat_id)
                return False
            first_token = text.split()[0]
            if first_token.startswith("/"):
                self.handle_command(chat_id, first_token)
                return True
            self._handle_natural_chat(chat_id, text)
            return True

        return False

    def _poll_loop(self) -> None:
        self.register_menu_commands()
        logger.info("Bitcoin Telegram Interactive Bot listening (/menu, /scan, /derivatives, /mt5, ...)")
        while not self._stop_event.is_set():
            try:
                resp = self._get(
                    f"{self._base_url}/getUpdates",
                    params={
                        "offset": self._offset,
                        "timeout": 20,
                        "allowed_updates": '["message","callback_query"]',
                    },
                    timeout=28,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    for upd in data.get("result", []):
                        uid = int(upd.get("update_id", 0))
                        if uid >= self._offset:
                            self._offset = uid + 1
                        try:
                            self.handle_update(upd)
                        except Exception as exc:
                            logger.exception("Error handling Telegram update %s: %s", uid, exc)
                else:
                    time.sleep(3)
            except Exception as exc:
                logger.debug("Telegram poll error: %s", exc)
                time.sleep(4)

    def start_background(self) -> bool:
        if not self.enabled:
            return False
        if self._thread is not None and self._thread.is_alive():
            return True
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._poll_loop, name="btc-telegram-bot", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop_event.set()
