# Bitcoin AI Multi-Robot Trading System (BTCUSD)

Sistem analisa dan eksekusi trading **Bitcoin (`BTCUSD` / `BTCUSDT`)** 24/7 yang dirancang khusus untuk karakteristik pasar kripto — menggabungkan **8 Robot Spesialis Bitcoin + PyTorch `HybridBitcoinNet` & GBDT Ensemble**, data **Derivatif Perpetual Futures (Funding Rate & Open Interest)**, **Crypto Fear & Greed Index**, **Telegram Bot Interaktif**, **Web Dashboard (`http://127.0.0.1:8788/`)**, dan **Expert Advisor MetaTrader 5 (`BitcoinAI_MasterBridge_EA.mq5`)**.

> Dirancang **100% bebas bentrok** agar bisa berjalan **berdampingan** dengan `06. Robot Analisa Emas Trading` di PC/VPS dan terminal MT5 yang sama (Port `8788` vs `8787`, file `btc_ai_signal.json` vs `gold_ai_signal.json`, Magic `20260701` vs `20260601`).

## 8 Robot Spesialis Bitcoin

1. **Robot Teknikal & VWAP (MTF)** (`technical`, bobot `22%`)
   - Analisa konfluensi multi-timeframe (`Scalping M5/M15/H1`, `Intraday M15/H1/H4`, `Swing H1/H4/D1`): EMA 9/21/50/200, **Rolling VWAP 48-bar**, RSI kalibrasi kripto, MACD, ADX/+DI/-DI, Volume-Breakout, Struktur Pasar, dan pola Candlestick.
2. **Robot AI Ensemble (`HybridBitcoinNet` + `HistGradientBoosting`)** (`neural_network`, bobot `22%`)
   - PyTorch Dual-Branch (**1D-CNN + 2-Layer GRU + Temporal Attention + Residual MLP**) + **HistGradientBoostingClassifier** dengan **30 fitur stasioner Bitcoin** (termasuk jarak VWAP, rasio wick stop-hunt, lonjakan volume, dan encoding siklikal jam 24/7 + efek weekend), *Triple-Barrier ATR Labeling*, dan *Monte Carlo Dropout*.
3. **Robot SMC & Likuidasi** (`smc_liquidity`, bobot `14%`)
   - Mendeteksi *Stop-Hunt / Liquidation Sweeps*, *Order Block*, *Fair Value Gap (FVG)*, zona *Premium/Discount*, serta magnet **Level Psikologis `$1,000` / `$5,000`** khas Bitcoin.
4. **Robot Derivatif (Funding Rate & Open Interest)** (`derivatives`, bobot `14%`) — *Khusus Bitcoin!*
   - Mengambil data live gratis dari **Binance Futures Public REST API** (tanpa API key): **Perpetual Funding Rate 8h** (deteksi *crowded longs* vs *short-squeeze zone*), matriks **Price + Open Interest 4h**, **Taker Buy/Sell Flow**, **Global Long/Short Ratio**, **Mark-Index Basis**, plus **Veto Pengaman** saat Funding ekstrem (`≥ 0.10%`).
5. **Robot Korelasi Kripto & Makro** (`crypto_macro`, bobot `10%`)
   - Mengukur konfluensi **ETH/BTC Breadth**, **NASDAQ (`^IXIC`)**, **DXY** (invers), **VIX** (invers risk-off jangka pendek — berlawanan dengan Emas!), dan **Gold (`GC=F`)**, dilengkapi **High-Impact USD Macro News Blackout Filter** (FOMC, CPI, NFP, PCE, Powell).
6. **Robot Sentimen & Fear/Greed** (`sentiment_fng`, bobot `10%`)
   - Menggabungkan **Alternative.me Crypto Fear & Greed Index** (termasuk perubahan 7 hari + logika kontrarian di ekstrem) dengan analisa NLP berita RSS kripto gratis (**CoinDesk, Cointelegraph, Yahoo BTC, Google News Bitcoin/ETF**) menggunakan kamus sentimen khusus Bitcoin (ETF inflow/outflow, BlackRock, whale accumulation, SEC, liquidation cascade, dll.).
7. **Robot Volatilitas 24/7 & Sesi Kripto** (`volatility_247`, bobot `8%`)
   - Memetakan rezim likuiditas 24/7 (**US ETF Wall Street**, **Europe/London**, **Asia/Tokyo-HK**, dan **Weekend 24/7 / CME Pre-Open**), mendeteksi *Bollinger Squeeze*, dan mem-**Veto** lonjakan *Flash Crash / Extreme ATR* (`> 3.2x` rata-rata).
8. **Robot Auditor Performa & Coach** (`performance_auditor`, advisory `0%`)
   - Melakukan audit *walk-forward* terhadap riwayat sinyal SQLite menggunakan ambang gerak proporsional Bitcoin (`≥ 0.08%`) untuk meranking akurasi tiap robot dan merekomendasikan bobot adaptif.

## Sumber Data Hybrid 4-Lapis
1. **MetaTrader 5 Lokal** (`BTCUSD`, `BTCUSDm`, `BTCUSD.vx`, `BITCOIN`, auto-discover `*BTC*USD*`)
2. **Binance Public Spot & Futures 24/7** (`BTCUSDT` — real-time tanpa API key, mendukung penarikan ribuan bar historis untuk training AI!)
3. **yfinance (`BTC-USD`)** sebagai cadangan
4. **Synthetic BTC Offline Mode (`--offline`)** untuk pengujian & pengembangan tanpa internet

## Setup Cepat (Windows)

1. Salin `.env.example` menjadi `.env`, lalu sesuaikan (gunakan **Bot Token Telegram terpisah** jika menjalankan bersama Robot Emas).
2. Latih model AI Ensemble Bitcoin (`HybridBitcoinNet + GBDT`):
   ```powershell
   .venv\Scripts\python.exe main.py train
   ```
3. Jalankan 1 kali scan analisa cepat:
   ```powershell
   .venv\Scripts\python.exe main.py scan
   ```
4. Jalankan sistem penuh (Dashboard `http://127.0.0.1:8788/` + Scanner + Telegram + MT5 Bridge):
   ```powershell
   .venv\Scripts\python.exe main.py run
   ```
   Atau cukup klik ganda `scripts\run_live_system.bat`.
5. Pasang EA MT5 mengikuti panduan di [`mt5_ea/INSTALL_MT5_GUIDE.md`](mt5_ea/INSTALL_MT5_GUIDE.md).

## Mode Uji Offline
```powershell
.venv\Scripts\python.exe main.py train --offline --bars 1200 --epochs 12
.venv\Scripts\python.exe main.py scan --offline
```

> **Disclaimer:** Aset kripto (Bitcoin/BTCUSD) memiliki volatilitas sangat tinggi dan diperdagangkan 24/7. Selalu lakukan *backtest* dan uji sistem ini di **Akun Demo MetaTrader 5** terlebih dahulu dengan manajemen risiko ketat.
