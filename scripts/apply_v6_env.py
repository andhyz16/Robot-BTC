"""Safely upgrade existing VPS .env thresholds to V6.2 Balanced Sniper 60%+ without touching secrets/MT5 path."""

from __future__ import annotations

from pathlib import Path
import re

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"

SNIPER_UPDATES = {
    "AUTO_TRADE_MIN_CONFIDENCE": "60.0",
    "MIN_RISK_REWARD": "1.50",
    "MIN_SNIPER_ROBOTS": "2",
    "MIN_SNIPER_ADX": "14.0",
    "ADAPTIVE_AUDITOR_WEIGHTING": "true",
    "TP1_RR": "1.2",
    "TP2_RR": "2.0",
    "TP3_RR": "3.2",
}


def main() -> None:
    if not ENV_PATH.exists():
        print("[INFO] .env belum ada, dilewati.")
        return

    text = ENV_PATH.read_text(encoding="utf-8")
    for key, val in SNIPER_UPDATES.items():
        pattern = rf"^\s*{re.escape(key)}\s*=.*$"
        if re.search(pattern, text, flags=re.MULTILINE):
            text = re.sub(pattern, f"{key}={val}", text, flags=re.MULTILINE)
        else:
            if text and not text.endswith("\n"):
                text += "\n"
            text += f"{key}={val}\n"

    ENV_PATH.write_text(text, encoding="utf-8")
    print("[OK] .env otomatis diperbarui ke Sniper >=60% (min 2 robot, ADX >=14, R:R >=1.50); token Telegram & MT5 tetap aman.")


if __name__ == "__main__":
    main()
