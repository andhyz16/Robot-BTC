# Panduan Menghubungkan & Deploy Bitcoin AI ke Windows VPS

Panduan ini dirancang supaya **Robot Bitcoin (`BTCUSD`)** bisa berjalan **24/7 di Windows VPS** — termasuk jika di VPS yang sama sudah terpasang **Robot Emas (`Robot-XAU`)**, tanpa bentrok sama sekali.

---

## Perbandingan Port & Identitas (Aman Berdampingan dengan Robot Emas)

| Komponen | Robot Emas (`Robot-XAU`) | Robot Bitcoin (`Robot-BTC`) |
|---|---|---|
| **Dashboard & HTTP Bridge** | `http://127.0.0.1:8787` | `http://127.0.0.1:8788` |
| **MT5 Common File** | `gold_ai_signal.json` | `btc_ai_signal.json` |
| **MT5 Magic Number** | `20260601` | `20260701` |
| **Database Lokal** | `artifacts/signals.db` | `artifacts/btc_signals.db` |
| **Model AI** | `artifacts/models/gold_hybrid_nn.pt` | `artifacts/models/btc_hybrid_nn.pt` |
| **Bot Telegram** | Bot Token Emas | **Wajib Bot Token terpisah** (buat bot baru di `@BotFather`) |

---

## Langkah 1 — Push Proyek dari PC Ini ke GitHub

1. Buka GitHub (`https://github.com/new`) lalu buat repository baru (misal: **`Robot-BTC`**, boleh Private atau Public, **jangan** centang README/gitignore karena sudah ada).
2. Di PC lokal ini, buka PowerShell di folder proyek `05. Robot Analisa BitcoinTrading` lalu jalankan:
   ```powershell
   git remote add origin https://github.com/andhyz16/Robot-BTC.git
   git push -u origin main
   ```

---

## Langkah 2 — Clone & Setup 1-Klik di Windows VPS

1. Masuk ke Windows VPS Anda via **Remote Desktop (RDP)**.
2. Buka PowerShell / CMD di folder tujuan (misal `C:\TradingBots\`), lalu clone:
   ```powershell
   git clone https://github.com/andhyz16/Robot-BTC.git
   cd Robot-BTC
   ```
3. Klik ganda **`scripts\vps_setup.bat`**. Skrip ini otomatis:
   - Membuat `.venv` dan menginstal semua paket (`torch`, `scikit-learn`, `fastapi`, `MetaTrader5`, dll.).
   - Membuat `.env` dari `.env.example`.
   - Menyalin `mt5_ea\BitcoinAI_MasterBridge_EA.mq5` langsung ke folder `MQL5\Experts\` MT5 Anda di VPS.

---

## Langkah 3 — Atur `.env` & Bot Telegram Khusus Bitcoin

1. Buat bot Telegram baru khusus Bitcoin di **`@BotFather`** (ketik `/newbot`, misal nama `Bitcoin AI Agent`) agar tidak bentrok polling dengan bot Emas.
2. Buka file `.env` di VPS lalu isi:
   ```env
   TRADING_MODE=intraday
   BTC_SYMBOL=BTCUSD
   BRIDGE_PORT=8788
   BRIDGE_API_KEY=btc-ai-local-secret-change-me

   TELEGRAM_ENABLED=true
   TELEGRAM_BOT_TOKEN=ISI_TOKEN_BOT_BITCOIN_DISINI
   TELEGRAM_CHAT_ID=ISI_CHAT_ID_ANDA_DISINI
   ```
   *(Opsional: jika tidak ingin EA entry di akhir pekan saat orderbook tipis, ubah `ALLOW_WEEKEND_TRADING=false`.)*

---

## Langkah 4 — Latih Model AI & Pasang EA di MT5 VPS

1. Klik ganda **`scripts\train_ai.bat`** di VPS untuk melatih `HybridBitcoinNet + HistGradientBoosting` menggunakan data historis BTC live (dari MT5 atau Binance 24/7).
2. Di **MetaTrader 5** VPS:
   - Buka **Tools → Options → Expert Advisors**:
     - Centang **Allow Algorithmic Trading**.
     - Centang **Allow WebRequest for listed URL**, lalu **tambahkan** `http://127.0.0.1:8788` *(jangan hapus `http://127.0.0.1:8787` milik Emas)*.
   - Tekan **F4** (MetaEditor) → buka `BitcoinAI_MasterBridge_EA.mq5` → klik **Compile (F7)**.
   - Buka chart **BTCUSD** (timeframe **M15** atau **M5**), tarik `BitcoinAI_MasterBridge_EA` ke chart.
   - Uji dulu di akun Demo atau mode `MODE_SIGNAL_ONLY` sebelum mengaktifkan `MODE_AUTO_TRADE`.

---

## Langkah 5 — Jalankan 24/7 + Auto-Start Saat VPS Reboot

1. Jalankan **`scripts\vps_run_watchdog.bat`** — sistem akan otomatis restart dalam 5 detik jika pernah terhenti.
2. (Rekomendasi) Klik kanan **`scripts\vps_autostart_register.bat` → Run as administrator** agar sistem otomatis berjalan setiap kali VPS reboot/login.
3. Kontrol penuh dari HP via **Telegram Bot Bitcoin** (`/menu`, `/scan`, `/derivatives`, `/mt5`, `/rekap`, `/mode`, `/pause`, `/resume`, `/train`).
4. Untuk update kode dari GitHub kapan saja di VPS, cukup klik ganda **`scripts\vps_update.bat`**.

---

## Tips Akses Dashboard Web VPS (`:8788`) dari Laptop/HP

Demi keamanan, **biarkan `BRIDGE_HOST=127.0.0.1`** (jangan buka port `8788` ke publik). Untuk membuka dashboard `http://127.0.0.1:8788/` dari luar VPS:
- **Cara termudah:** Buka langsung lewat browser di dalam RDP VPS, atau
- **Tailscale (Gratis & Terenkripsi):** Instal Tailscale di VPS & laptop/HP Anda, lalu ubah `BRIDGE_HOST` di `.env` menjadi IP Tailscale VPS (misal `100.x.y.z`), sehingga dashboard bisa dibuka dari HP hanya oleh perangkat milik Anda.
