# Panduan Instalasi EA Bitcoin AI di MetaTrader 5 (BTCUSD)

EA `BitcoinAI_MasterBridge_EA.mq5` dirancang agar bisa berjalan **berdampingan tanpa bentrok** dengan EA Gold (`8787` / Magic `20260601`):
- **HTTP Bridge Port:** `http://127.0.0.1:8788`
- **Common File:** `btc_ai_signal.json`
- **Magic Number:** `20260701`

## Langkah Instalasi

1. Buka **MetaTrader 5** di PC/VPS Anda.
2. Klik menu **File → Open Data Folder**.
3. Masuk ke folder `MQL5\Experts\` lalu salin file `BitcoinAI_MasterBridge_EA.mq5` ke dalamnya.
4. Tekan **F4** untuk membuka **MetaEditor**, buka `BitcoinAI_MasterBridge_EA.mq5`, lalu klik **Compile (F7)** hingga `0 errors`.
5. Kembali ke MetaTrader 5, buka **Tools → Options → Expert Advisors**:
   - Centang **Allow Algorithmic Trading**.
   - Centang **Allow WebRequest for listed URL**, lalu tambahkan:
     - `http://127.0.0.1:8788`
   *(Catatan: meski WebRequest tidak ditambahkan, EA tetap otomatis fallback membaca file `btc_ai_signal.json` di folder `Common\Files`!)*
6. Buka chart **BTCUSD** (atau simbol Bitcoin broker Anda seperti `BTCUSDm`, `BTCUSD.vx`, `BITCOIN`) timeframe **M15** (atau **M5** untuk scalping).
7. Drag `BitcoinAI_MasterBridge_EA` dari panel Navigator ke chart BTCUSD.
8. Sesuaikan parameter penting:
   - `InpExecutionMode`: Mulai dari `MODE_SIGNAL_ONLY` atau gunakan **Akun Demo** dulu sebelum `MODE_AUTO_TRADE`.
   - `InpSlTpMode`: Biarkan `SLTP_PYTHON_DYNAMIC` agar SL/TP otomatis mengikuti ATR & struktur harga Bitcoin.
   - `InpMaxSpreadUsd`: Sesuaikan dengan spread wajar broker Anda (default `$80`).
   - `InpAllowWeekend`: Set `false` jika Anda tidak ingin EA membuka posisi baru saat likuiditas tipis Sabtu–Minggu.
9. Jalankan backend Python dengan double-click `scripts\run_live_system.bat` (atau `.venv\Scripts\python.exe main.py run`).
10. Dashboard Bitcoin AI akan terbuka di `http://127.0.0.1:8788/` dan HUD di chart MT5 akan menampilkan skor 8 robot secara live!
