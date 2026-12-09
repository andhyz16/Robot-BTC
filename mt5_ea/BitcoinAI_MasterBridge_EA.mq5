//+------------------------------------------------------------------+
//|                                    BitcoinAI_MasterBridge_EA.mq5 |
//|                   Bitcoin AI Multi-Robot Trading System (BTCUSD) |
//|  Connects MetaTrader 5 to 8 Bitcoin AI/Derivatives/SMC Robots    |
//+------------------------------------------------------------------+
#property copyright "Bitcoin AI Multi-Robot System"
#property version   "1.00"
#property description "Auto-Trade & Signal Dashboard EA for BTCUSD powered by 8 Bitcoin AI/Derivatives Robots"

#include <Trade\Trade.mqh>

//--- Enums
enum ENUM_EXECUTION_MODE
{
   MODE_AUTO_TRADE  = 0, // Auto-Trade (Eksekusi Otomatis dengan Filter Risiko)
   MODE_SIGNAL_ONLY = 1  // Signal & Dashboard Only (Tanpa Eksekusi Otomatis)
};

enum ENUM_BRIDGE_SOURCE
{
   BRIDGE_AUTO_HTTP_THEN_FILE = 0, // Otomatis: HTTP Bridge lalu fallback File Common
   BRIDGE_COMMON_FILE_ONLY    = 1, // File Common Saja (Tanpa perlu setting WebRequest)
   BRIDGE_HTTP_ONLY           = 2  // HTTP Local Bridge Saja
};

enum ENUM_TP_TARGET
{
   TP_TARGET_1 = 1, // Take Profit 1 (Konservatif)
   TP_TARGET_2 = 2, // Take Profit 2 (Seimbang - Rekomendasi)
   TP_TARGET_3 = 3  // Take Profit 3 (Agresif)
};

enum ENUM_SLTP_MODE
{
   SLTP_PYTHON_DYNAMIC = 0, // Dinamis dari Python (Berbasis ATR + Swing BTC - Rekomendasi)
   SLTP_FIXED_USD      = 1  // Fixed USD (Atur jarak TP & SL dalam Dolar langsung di EA)
};

//--- Input Parameters
input group "=== 1. Mode & Koneksi Bridge (Port 8788, pisah dari Gold 8787) ==="
input ENUM_EXECUTION_MODE InpExecutionMode    = MODE_AUTO_TRADE;
input ENUM_BRIDGE_SOURCE  InpBridgeSource     = BRIDGE_AUTO_HTTP_THEN_FILE;
input string              InpBridgeUrl        = "http://127.0.0.1:8788/api/v1/signal/latest";
input string              InpExecutionUrl     = "http://127.0.0.1:8788/api/v1/execution";
input string              InpApiKey           = "btc-ai-local-secret-change-me";
input string              InpCommonFileName   = "btc_ai_signal.json";
input int                 InpPollSeconds      = 5;       // Interval cek sinyal baru (detik)
input int                 InpMaxSignalAgeSec  = 900;     // Abaikan sinyal lebih tua dari 15 menit

input group "=== 2. Filter Keyakinan, Arah, Spread (USD) & Weekend ==="
input double              InpMinConfidence     = 60.0;    // Sniper Mode: Keyakinan minimal (%) untuk Auto-Trade
input bool                InpRespectPyGate     = true;    // Hormati filter Sniper/Trend/S&R/News dari Python
input bool                InpOnlyBuy          = false;   // Hanya izinkan BUY (Long)
input bool                InpOnlySell         = false;   // Hanya izinkan SELL (Short)
input double              InpMaxSpreadUsd     = 80.0;    // Maksimal spread BTCUSD dalam USD (misal $80)
input int                 InpMaxOpenPositions  = 1;       // Maksimal posisi aktif bersamaan
input int                 InpSlCooldownMinutes = 45;      // Jeda (menit) sebelum entry arah SAMA pasca-SL (anti-revenge)
input bool                InpCloseOnOpposite   = false;   // Tutup posisi jika muncul sinyal berlawanan kuat
input bool                InpAllowWeekend     = true;    // Izinkan auto-trade Sabtu-Minggu (24/7)

input group "=== 3. Take Profit & Stop Loss (Mode Dinamis ATR atau Fixed USD) ==="
input ENUM_SLTP_MODE      InpSlTpMode         = SLTP_PYTHON_DYNAMIC;
input ENUM_TP_TARGET      InpTpTarget         = TP_TARGET_2; // Target TP jika mode Python Dinamis
input double              InpTakeProfitUsd    = 900.0;   // TakeProfit Fixed USD (jika SLTP_FIXED_USD)
input double              InpStopLossUsd      = 550.0;   // StopLoss Fixed USD (jika SLTP_FIXED_USD)

input group "=== 4. Manajemen Risiko & Lot (Sniper Auto-Lot 2.5% + Skala Volatilitas) ==="
input bool                InpUseRiskSizing     = true;    // Hitung lot otomatis berbasis % risiko SL (mengikuti saldo!)
input double              InpRiskPercent       = 2.5;     // Risiko per trade Sniper (% dari Balance -> ~0.03-0.04 lot di 1k USC)
input bool                InpApplyVolScale     = true;    // Perkecil lot otomatis saat volatilitas tinggi/weekend
input double              InpFixedLot          = 0.02;    // Lot tetap jika Risk Sizing = false
input double              InpMaxLot            = 0.30;    // Batas maksimal lot pengaman (otomatis membesar seiring saldo)
input double              InpMaxDailyLossPct   = 6.0;     // Rem darurat: Stop Auto-Trade jika rugi harian >= % ini

input group "=== 5. Partial TP1, Breakeven, Trailing & TP Runner (Anti-Wick BTC) ==="
input bool                InpUsePartialTp1     = true;    // Tutup sebagian lot saat TP1 tercapai (amankan profit tunai!)
input double              InpPartialClosePct   = 40.0;    // Persentase lot ditutup saat TP1 (misal 40% dari 0.03-0.05 lot)
input double              InpPartialTriggerPct = 58.0;    // Pemicu Partial TP1 (% dari jarak TP utama, ~TP1 1:1.2)
input double              InpPartialBeLockUsd  = 120.0;   // Kunci SL sisa lot ke profit ($) setelah Partial TP1 sukses
input bool                InpUseBreakeven      = true;    // Pindahkan SL ke Breakeven saat profit sudah jauh
input double              InpBeTriggerPctOfTp = 65.0;    // Aktifkan BE setelah profit mencapai % jarak TP (0 = pakai USD)
input double              InpBeTriggerUsd     = 650.0;   // Minimal profit ($) untuk BE (juga batas bawah jika pakai % TP)
input double              InpBeLockUsd        = 150.0;   // Kunci profit ($) saat BE aktif (jauh dari noise spread!)
input bool                InpUseTrailingStop  = true;    // Trailing Stop On/Off
input double              InpTrailFromUsd     = 750.0;   // Mulai trailing setelah profit ($)
input double              InpTrailDistUsd     = 450.0;   // Jarak trailing SL di belakang harga ($) agar lega untuk BTC
input double              InpTrailStepUsd     = 35.0;    // Minimal perubahan SL ($) sebelum modify
input bool                InpUseTpExtension   = true;    // Aktifkan TP Runner (Geser TP maju saat dekat TP)
input double              InpTpExtTriggerUsd  = 150.0;   // Jarak sisa ke TP ($) untuk memicu geser TP
input double              InpTpExtStepUsd     = 500.0;   // Tambahan jarak TP maju ($) tiap ekstensi
input double              InpTpExtLockUsd     = 280.0;   // Tarik SL mengunci profit ($) di belakang harga
input int                 InpMaxTpExtensions  = 3;       // Maksimal kali geser TP per trade (0 = tanpa batas)

input group "=== 6. Identitas & Tampilan ==="
input ulong               InpMagicNumber      = 20260701;
input string              InpOrderComment     = "BitcoinAI_MultiRobot";
input bool                InpShowDashboard    = true;
input bool                InpPopupAlert       = true;

//--- Global State
CTrade g_trade;
string g_lastTradedSignalId = "";
string g_lastAlertSignalId  = "";
string g_lastChannelUsed    = "NONE";
string g_lastStatusMsg      = "Menunggu sinyal BTC dari Python...";
ulong  g_lastExtTicket      = 0;
int    g_lastExtCount       = 0;
ulong  g_lastPartialTicket  = 0;

struct SignalData
{
   bool   valid;
   string signal_id;
   string timestamp_utc;
   long   epoch_utc;
   string symbol;
   string timeframe;
   string decision;
   double buy_confidence;
   double sell_confidence;
   double neutral_confidence;
   double final_confidence;
   int    auto_trade_allowed;
   int    manual_approved;
   string control_mode;
   string blocked_reason;
   string data_source;
   double price;
   double spread_usd;
   double funding_rate_pct;
   int    fear_greed_index;
   double entry;
   double sl;
   double tp1;
   double tp2;
   double tp3;
   double atr;
   double rr_tp2;
   double risk_scale;
   string tech_dir;
   double tech_score;
   string nn_dir;
   double nn_score;
   string sr_dir;
   double sr_score;
   string smc_dir;
   double smc_score;
   string deriv_dir;
   double deriv_score;
   string macro_dir;
   double macro_score;
   string sent_dir;
   double sent_score;
   string vol_dir;
   double vol_score;
   string audit_dir;
   string summary;
};

SignalData g_sig;

//+------------------------------------------------------------------+
//| Helper: Select best broker order filling mode                    |
//+------------------------------------------------------------------+
ENUM_ORDER_TYPE_FILLING DetectFillingMode()
{
   long filling = SymbolInfoInteger(_Symbol, SYMBOL_FILLING_MODE);
   if((filling & SYMBOL_FILLING_FOK) == SYMBOL_FILLING_FOK)
      return ORDER_FILLING_FOK;
   if((filling & SYMBOL_FILLING_IOC) == SYMBOL_FILLING_IOC)
      return ORDER_FILLING_IOC;
   return ORDER_FILLING_RETURN;
}

//+------------------------------------------------------------------+
//| Lightweight Flat JSON Parsers                                    |
//+------------------------------------------------------------------+
string JsonExtractRaw(const string &json, const string &key)
{
   string pattern = "\"" + key + "\"";
   int pos = StringFind(json, pattern);
   if(pos < 0) return "";
   int colon = StringFind(json, ":", pos + StringLen(pattern));
   if(colon < 0) return "";

   int i = colon + 1;
   int len = StringLen(json);
   while(i < len)
   {
      ushort ch = StringGetCharacter(json, i);
      if(ch != ' ' && ch != '\t' && ch != '\r' && ch != '\n')
         break;
      i++;
   }
   if(i >= len) return "";

   if(StringGetCharacter(json, i) == '\"')
   {
      i++;
      int start = i;
      while(i < len)
      {
         ushort ch = StringGetCharacter(json, i);
         if(ch == '\"' && StringGetCharacter(json, i - 1) != '\\')
            break;
         i++;
      }
      return StringSubstr(json, start, i - start);
   }
   else
   {
      int start = i;
      while(i < len)
      {
         ushort ch = StringGetCharacter(json, i);
         if(ch == ',' || ch == '}' || ch == '\r' || ch == '\n')
            break;
         i++;
      }
      string val = StringSubstr(json, start, i - start);
      StringTrimLeft(val);
      StringTrimRight(val);
      return val;
   }
}

string JsonGetString(const string &json, const string &key, const string defVal = "")
{
   string v = JsonExtractRaw(json, key);
   return (StringLen(v) > 0) ? v : defVal;
}

double JsonGetDouble(const string &json, const string &key, const double defVal = 0.0)
{
   string v = JsonExtractRaw(json, key);
   if(StringLen(v) == 0 || v == "null") return defVal;
   return StringToDouble(v);
}

long JsonGetLong(const string &json, const string &key, const long defVal = 0)
{
   string v = JsonExtractRaw(json, key);
   if(StringLen(v) == 0 || v == "null") return defVal;
   return StringToInteger(v);
}

bool ParseSignalJson(const string &json, SignalData &out)
{
   out.valid = false;
   if(StringLen(json) < 20) return false;

   out.signal_id = JsonGetString(json, "signal_id", "");
   if(StringLen(out.signal_id) == 0) return false;

   out.timestamp_utc      = JsonGetString(json, "timestamp_utc", "");
   out.epoch_utc          = JsonGetLong(json, "epoch_utc", 0);
   out.symbol             = JsonGetString(json, "symbol", _Symbol);
   out.timeframe          = JsonGetString(json, "timeframe", "M15");
   out.decision           = JsonGetString(json, "decision", "WAIT");
   out.buy_confidence     = JsonGetDouble(json, "buy_confidence", 0.0);
   out.sell_confidence    = JsonGetDouble(json, "sell_confidence", 0.0);
   out.neutral_confidence = JsonGetDouble(json, "neutral_confidence", 100.0);
   out.final_confidence   = JsonGetDouble(json, "final_confidence", 0.0);
   out.auto_trade_allowed = (int)JsonGetLong(json, "auto_trade_allowed", 0);
   out.manual_approved    = (int)JsonGetLong(json, "manual_approved", 0);
   out.control_mode       = JsonGetString(json, "control_mode", "AUTO");
   out.blocked_reason     = JsonGetString(json, "blocked_reason", "");
   out.data_source        = JsonGetString(json, "data_source", "");
   out.price              = JsonGetDouble(json, "price", 0.0);
   out.spread_usd         = JsonGetDouble(json, "spread_usd", 0.0);
   out.funding_rate_pct   = JsonGetDouble(json, "funding_rate_pct", 0.0);
   out.fear_greed_index   = (int)JsonGetLong(json, "fear_greed_index", -1);
   out.entry              = JsonGetDouble(json, "entry", 0.0);
   out.sl                 = JsonGetDouble(json, "sl", 0.0);
   out.tp1                = JsonGetDouble(json, "tp1", 0.0);
   out.tp2                = JsonGetDouble(json, "tp2", 0.0);
   out.tp3                = JsonGetDouble(json, "tp3", 0.0);
   out.atr                = JsonGetDouble(json, "atr", 0.0);
   out.rr_tp2             = JsonGetDouble(json, "rr_tp2", 0.0);
   out.risk_scale         = JsonGetDouble(json, "risk_scale", 1.0);
   out.tech_dir           = JsonGetString(json, "tech_dir", "NA");
   out.tech_score         = JsonGetDouble(json, "tech_score", 0.0);
   out.nn_dir             = JsonGetString(json, "nn_dir", "NA");
   out.nn_score           = JsonGetDouble(json, "nn_score", 0.0);
   out.sr_dir             = JsonGetString(json, "sr_dir", "NA");
   out.sr_score           = JsonGetDouble(json, "sr_score", 0.0);
   out.smc_dir            = JsonGetString(json, "smc_dir", "NA");
   out.smc_score          = JsonGetDouble(json, "smc_score", 0.0);
   out.deriv_dir          = JsonGetString(json, "deriv_dir", "NA");
   out.deriv_score        = JsonGetDouble(json, "deriv_score", 0.0);
   out.macro_dir          = JsonGetString(json, "macro_dir", "NA");
   out.macro_score        = JsonGetDouble(json, "macro_score", 0.0);
   out.sent_dir           = JsonGetString(json, "sent_dir", "NA");
   out.sent_score         = JsonGetDouble(json, "sent_score", 0.0);
   out.vol_dir            = JsonGetString(json, "vol_dir", "NA");
   out.vol_score          = JsonGetDouble(json, "vol_score", 0.0);
   out.audit_dir          = JsonGetString(json, "audit_dir", "NA");
   out.summary            = JsonGetString(json, "summary", "");
   out.valid              = true;
   return true;
}

//+------------------------------------------------------------------+
//| Bridge Transports: HTTP + MT5 Common\Files JSON                  |
//+------------------------------------------------------------------+
bool FetchFromHttp(string &jsonOut)
{
   string url = InpBridgeUrl;
   if(StringLen(InpApiKey) > 0)
   {
      string sep = (StringFind(url, "?") >= 0) ? "&" : "?";
      url = url + sep + "api_key=" + InpApiKey;
   }

   char postData[];
   char result[];
   string resultHeaders = "";
   string headers = "Accept: application/json\r\n";

   ResetLastError();
   int code = WebRequest("GET", url, headers, 3000, postData, result, resultHeaders);
   if(code == 200)
   {
      jsonOut = CharArrayToString(result, 0, WHOLE_ARRAY, CP_UTF8);
      return true;
   }
   return false;
}

bool FetchFromCommonFile(string &jsonOut)
{
   int handle = FileOpen(InpCommonFileName, FILE_READ | FILE_BIN | FILE_COMMON | FILE_SHARE_READ | FILE_SHARE_WRITE);
   if(handle == INVALID_HANDLE)
      return false;

   ulong size = FileSize(handle);
   if(size == 0 || size > 65536)
   {
      FileClose(handle);
      return false;
   }

   uchar buffer[];
   ArrayResize(buffer, (int)size);
   uint readBytes = FileReadArray(handle, buffer, 0, (int)size);
   FileClose(handle);
   if(readBytes == 0) return false;

   jsonOut = CharArrayToString(buffer, 0, WHOLE_ARRAY, CP_UTF8);
   return true;
}

void ReportExecutionToBridge(const string signalId, const string status, const ulong ticket,
                             const string action, const double vol, const double fillPrice,
                             const double sl, const double tp, const string msg)
{
   if(InpBridgeSource == BRIDGE_COMMON_FILE_ONLY) return;

   string url = InpExecutionUrl;
   if(StringLen(InpApiKey) > 0)
   {
      string sep = (StringFind(url, "?") >= 0) ? "&" : "?";
      url = url + sep + "api_key=" + InpApiKey;
   }

   string body = StringFormat(
      "{\"signal_id\":\"%s\",\"status\":\"%s\",\"ticket\":%I64u,\"action\":\"%s\",\"volume\":%.2f,\"fill_price\":%.2f,\"sl\":%.2f,\"tp\":%.2f,\"message\":\"%s\"}",
      signalId, status, ticket, action, vol, fillPrice, sl, tp, msg
   );

   char postData[];
   StringToCharArray(body, postData, 0, StringLen(body), CP_UTF8);
   char result[];
   string resHeaders = "";
   string headers = "Content-Type: application/json\r\n";

   WebRequest("POST", url, headers, 2000, postData, result, resHeaders);
}

//+------------------------------------------------------------------+
//| Risk & Portfolio Checks                                          |
//+------------------------------------------------------------------+
int CountOpenPositions(int &buyCount, int &sellCount)
{
   buyCount = 0;
   sellCount = 0;
   int total = PositionsTotal();
   for(int i = 0; i < total; i++)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC) != InpMagicNumber) continue;

      long ptype = PositionGetInteger(POSITION_TYPE);
      if(ptype == POSITION_TYPE_BUY) buyCount++;
      if(ptype == POSITION_TYPE_SELL) sellCount++;
   }
   return buyCount + sellCount;
}

double GetTodayProfitLoss()
{
   MqlDateTime dt;
   TimeToStruct(TimeCurrent(), dt);
   dt.hour = 0; dt.min = 0; dt.sec = 0;
   datetime dayStart = StructToTime(dt);

   double realized = 0.0;
   if(HistorySelect(dayStart, TimeCurrent()))
   {
      int deals = HistoryDealsTotal();
      for(int i = 0; i < deals; i++)
      {
         ulong dealTicket = HistoryDealGetTicket(i);
         if(dealTicket == 0) continue;
         if((ulong)HistoryDealGetInteger(dealTicket, DEAL_MAGIC) != InpMagicNumber) continue;
         realized += HistoryDealGetDouble(dealTicket, DEAL_PROFIT)
                   + HistoryDealGetDouble(dealTicket, DEAL_SWAP)
                   + HistoryDealGetDouble(dealTicket, DEAL_COMMISSION);
      }
   }

   double floating = 0.0;
   for(int i = 0; i < PositionsTotal(); i++)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC) != InpMagicNumber) continue;
      floating += PositionGetDouble(POSITION_PROFIT) + PositionGetDouble(POSITION_SWAP);
   }
   return realized + floating;
}

double CalculateLotSize(const double slDistancePrice)
{
   double minLot  = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double maxLot  = MathMin(SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX), InpMaxLot);
   double lotStep = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   if(lotStep <= 0.0) lotStep = 0.01;

   double rawLot = InpFixedLot;
   if(InpUseRiskSizing && slDistancePrice > 0.0)
   {
      double balance   = AccountInfoDouble(ACCOUNT_BALANCE);
      double scale     = InpApplyVolScale ? MathMax(0.4, MathMin(1.0, g_sig.risk_scale)) : 1.0;
      double riskMoney = balance * (InpRiskPercent / 100.0) * scale;
      double tickValue = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE);
      double tickSize  = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
      if(tickValue > 0.0 && tickSize > 0.0)
      {
         double lossPerLot = (slDistancePrice / tickSize) * tickValue;
         if(lossPerLot > 0.0)
            rawLot = riskMoney / lossPerLot;
      }
   }

   double steps = MathFloor(rawLot / lotStep);
   double normLot = steps * lotStep;
   normLot = MathMax(minLot, MathMin(maxLot, normLot));
   return NormalizeDouble(normLot, 2);
}

void CloseOppositePositions(const string incomingDecision)
{
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC) != InpMagicNumber) continue;

      long ptype = PositionGetInteger(POSITION_TYPE);
      if(incomingDecision == "BUY" && ptype == POSITION_TYPE_SELL)
         g_trade.PositionClose(ticket);
      if(incomingDecision == "SELL" && ptype == POSITION_TYPE_BUY)
         g_trade.PositionClose(ticket);
   }
}

int CloseAllOwnPositions()
{
   int closed = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC) != InpMagicNumber) continue;
      if(g_trade.PositionClose(ticket))
         closed++;
   }
   return closed;
}

bool IsWeekendUtc()
{
   MqlDateTime dt;
   TimeToStruct(TimeGMT(), dt);
   return (dt.day_of_week == 0 || dt.day_of_week == 6);
}

bool IsInSameDirectionSlCooldown(const string incomingDecision, int &remainingMin)
{
   remainingMin = 0;
   if(InpSlCooldownMinutes <= 0) return false;

   datetime nowServer = TimeCurrent();
   datetime lookback  = nowServer - (InpSlCooldownMinutes * 60) - 60;
   if(!HistorySelect(lookback, nowServer + 60)) return false;

   int deals = HistoryDealsTotal();
   datetime latestLossTime = 0;
   string latestLossDir = "";

   for(int i = 0; i < deals; i++)
   {
      ulong dealTicket = HistoryDealGetTicket(i);
      if(dealTicket == 0) continue;
      if(HistoryDealGetString(dealTicket, DEAL_SYMBOL) != _Symbol) continue;
      if((ulong)HistoryDealGetInteger(dealTicket, DEAL_MAGIC) != InpMagicNumber) continue;

      long entryType = HistoryDealGetInteger(dealTicket, DEAL_ENTRY);
      if(entryType != DEAL_ENTRY_OUT && entryType != DEAL_ENTRY_INOUT) continue;

      double pnl = HistoryDealGetDouble(dealTicket, DEAL_PROFIT)
                 + HistoryDealGetDouble(dealTicket, DEAL_SWAP)
                 + HistoryDealGetDouble(dealTicket, DEAL_COMMISSION);
      if(pnl >= 0.0) continue;

      datetime dTime = (datetime)HistoryDealGetInteger(dealTicket, DEAL_TIME);
      if(dTime >= latestLossTime)
      {
         latestLossTime = dTime;
         // Closing deal type is opposite of original position direction
         long dType = HistoryDealGetInteger(dealTicket, DEAL_TYPE);
         latestLossDir = (dType == DEAL_TYPE_BUY) ? "SELL" : "BUY";
      }
   }

   if(latestLossTime > 0 && latestLossDir == incomingDecision)
   {
      long elapsedSec = (long)(nowServer - latestLossTime);
      long coolSec    = (long)InpSlCooldownMinutes * 60;
      if(elapsedSec >= 0 && elapsedSec < coolSec)
      {
         remainingMin = (int)((coolSec - elapsedSec + 59) / 60);
         return true;
      }
   }
   return false;
}

//+------------------------------------------------------------------+
//| Active Position Management in USD: BE, Trailing & TP Runner      |
//+------------------------------------------------------------------+
void ManageOpenPositions()
{
   if(!InpUsePartialTp1 && !InpUseBreakeven && !InpUseTrailingStop && !InpUseTpExtension) return;

   double point      = SymbolInfoDouble(_Symbol, SYMBOL_POINT);
   int    digits     = (int)SymbolInfoInteger(_Symbol, SYMBOL_DIGITS);
   double bid        = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double ask        = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double minLot     = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double lotStep    = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   if(lotStep <= 0.0) lotStep = 0.01;
   double minStep    = MathMax(point, InpTrailStepUsd);
   double brokerStop = MathMax(10.0, (double)SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) + 5.0) * point;

   for(int i = 0; i < PositionsTotal(); i++)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC) != InpMagicNumber) continue;

      long   ptype  = PositionGetInteger(POSITION_TYPE);
      double openP  = PositionGetDouble(POSITION_PRICE_OPEN);
      double curVol = PositionGetDouble(POSITION_VOLUME);
      double curSL  = PositionGetDouble(POSITION_SL);
      double curTP  = PositionGetDouble(POSITION_TP);
      double newSL  = curSL;
      double newTP  = curTP;
      bool   tpExtended = false;

      if(ticket != g_lastExtTicket)
      {
         g_lastExtTicket = ticket;
         g_lastExtCount  = 0;
      }

      if(ptype == POSITION_TYPE_BUY)
      {
         double profitUsd = bid - openP;
         double tpDistUsd = (curTP > openP) ? (curTP - openP) : 0.0;

         // Partial TP1 Profit Banking + Risk-Free Lock on remaining lot
         if(InpUsePartialTp1 && ticket != g_lastPartialTicket && tpDistUsd > 0.0 &&
            profitUsd >= tpDistUsd * (InpPartialTriggerPct / 100.0))
         {
            double rawClose = curVol * (InpPartialClosePct / 100.0);
            double closeVol = NormalizeDouble(MathFloor(rawClose / lotStep) * lotStep, 2);
            if(closeVol < minLot) closeVol = minLot;
            if(curVol - closeVol >= minLot)
            {
               if(g_trade.PositionClosePartial(ticket, closeVol))
               {
                  g_lastPartialTicket = ticket;
                  double lockSL = NormalizeDouble(openP + InpPartialBeLockUsd, digits);
                  if(lockSL < bid - brokerStop && (curSL == 0.0 || lockSL > curSL))
                     g_trade.PositionModify(ticket, lockSL, curTP);
                  g_lastStatusMsg = StringFormat("PARTIAL TP1: Tutup %.2f lot | Sisa BE +$%.0f", closeVol, InpPartialBeLockUsd);
                  Print(g_lastStatusMsg);
                  continue;
               }
            }
            else
            {
               g_lastPartialTicket = ticket;
            }
         }
         double effBeTrigger = InpBeTriggerUsd;
         if(InpBeTriggerPctOfTp > 0.0 && tpDistUsd > 0.0)
            effBeTrigger = MathMax(InpBeTriggerUsd, tpDistUsd * (InpBeTriggerPctOfTp / 100.0));

         if(InpUseBreakeven && profitUsd >= effBeTrigger)
         {
            double beSL = NormalizeDouble(openP + InpBeLockUsd, digits);
            if(curSL == 0.0 || beSL > curSL)
               newSL = beSL;
         }
         if(InpUseTrailingStop && profitUsd >= InpTrailFromUsd)
         {
            double trailSL = NormalizeDouble(bid - InpTrailDistUsd, digits);
            if(trailSL > newSL)
               newSL = trailSL;
         }
         if(InpUseTpExtension && curTP > openP && bid > openP &&
            (InpMaxTpExtensions == 0 || g_lastExtCount < InpMaxTpExtensions))
         {
            double distToTpUsd = curTP - bid;
            if(distToTpUsd <= InpTpExtTriggerUsd)
            {
               double candidateTP = NormalizeDouble(curTP + InpTpExtStepUsd, digits);
               double lockSL      = NormalizeDouble(bid - InpTpExtLockUsd, digits);
               double minProfitSL = NormalizeDouble(openP + 25.0, digits);
               if(lockSL < minProfitSL) lockSL = minProfitSL;
               if(lockSL < bid - brokerStop && lockSL > newSL)
                  newSL = lockSL;
               if(candidateTP > bid + brokerStop)
               {
                  newTP      = candidateTP;
                  tpExtended = true;
               }
            }
         }

         bool slChanged = (newSL > curSL + minStep && newSL < bid - brokerStop);
         if(tpExtended || slChanged)
         {
            double finalSL = slChanged ? newSL : curSL;
            double finalTP = tpExtended ? newTP : curTP;
            if(g_trade.PositionModify(ticket, finalSL, finalTP) && tpExtended)
            {
               g_lastExtCount++;
               g_lastStatusMsg = StringFormat("TP RUNNER #%d: TP->$%.0f | SL->$%.0f", g_lastExtCount, finalTP, finalSL);
               Print(g_lastStatusMsg);
            }
         }
      }
      else if(ptype == POSITION_TYPE_SELL)
      {
         double profitUsd = openP - ask;
         double tpDistUsd = (curTP > 0.0 && curTP < openP) ? (openP - curTP) : 0.0;

         // Partial TP1 Profit Banking + Risk-Free Lock on remaining lot
         if(InpUsePartialTp1 && ticket != g_lastPartialTicket && tpDistUsd > 0.0 &&
            profitUsd >= tpDistUsd * (InpPartialTriggerPct / 100.0))
         {
            double rawClose = curVol * (InpPartialClosePct / 100.0);
            double closeVol = NormalizeDouble(MathFloor(rawClose / lotStep) * lotStep, 2);
            if(closeVol < minLot) closeVol = minLot;
            if(curVol - closeVol >= minLot)
            {
               if(g_trade.PositionClosePartial(ticket, closeVol))
               {
                  g_lastPartialTicket = ticket;
                  double lockSL = NormalizeDouble(openP - InpPartialBeLockUsd, digits);
                  if(lockSL > ask + brokerStop && (curSL == 0.0 || lockSL < curSL))
                     g_trade.PositionModify(ticket, lockSL, curTP);
                  g_lastStatusMsg = StringFormat("PARTIAL TP1: Tutup %.2f lot | Sisa BE +$%.0f", closeVol, InpPartialBeLockUsd);
                  Print(g_lastStatusMsg);
                  continue;
               }
            }
            else
            {
               g_lastPartialTicket = ticket;
            }
         }
         double effBeTrigger = InpBeTriggerUsd;
         if(InpBeTriggerPctOfTp > 0.0 && tpDistUsd > 0.0)
            effBeTrigger = MathMax(InpBeTriggerUsd, tpDistUsd * (InpBeTriggerPctOfTp / 100.0));

         if(InpUseBreakeven && profitUsd >= effBeTrigger)
         {
            double beSL = NormalizeDouble(openP - InpBeLockUsd, digits);
            if(curSL == 0.0 || beSL < curSL)
               newSL = beSL;
         }
         if(InpUseTrailingStop && profitUsd >= InpTrailFromUsd)
         {
            double trailSL = NormalizeDouble(ask + InpTrailDistUsd, digits);
            if(newSL == 0.0 || trailSL < newSL)
               newSL = trailSL;
         }
         if(InpUseTpExtension && curTP > 0.0 && curTP < openP && ask < openP &&
            (InpMaxTpExtensions == 0 || g_lastExtCount < InpMaxTpExtensions))
         {
            double distToTpUsd = ask - curTP;
            if(distToTpUsd <= InpTpExtTriggerUsd)
            {
               double candidateTP = NormalizeDouble(curTP - InpTpExtStepUsd, digits);
               double lockSL      = NormalizeDouble(ask + InpTpExtLockUsd, digits);
               double minProfitSL = NormalizeDouble(openP - 25.0, digits);
               if(lockSL > minProfitSL) lockSL = minProfitSL;
               if(lockSL > ask + brokerStop && (newSL == 0.0 || lockSL < newSL))
                  newSL = lockSL;
               if(candidateTP > 0.0 && candidateTP < ask - brokerStop)
               {
                  newTP      = candidateTP;
                  tpExtended = true;
               }
            }
         }

         bool slChanged = ((curSL == 0.0 || newSL < curSL - minStep) && newSL > ask + brokerStop);
         if(tpExtended || slChanged)
         {
            double finalSL = slChanged ? newSL : curSL;
            double finalTP = tpExtended ? newTP : curTP;
            if(g_trade.PositionModify(ticket, finalSL, finalTP) && tpExtended)
            {
               g_lastExtCount++;
               g_lastStatusMsg = StringFormat("TP RUNNER #%d: TP->$%.0f | SL->$%.0f", g_lastExtCount, finalTP, finalSL);
               Print(g_lastStatusMsg);
            }
         }
      }
   }
}

//+------------------------------------------------------------------+
//| Execute Trade Based on Verified Bitcoin Multi-Robot Signal       |
//+------------------------------------------------------------------+
void ProcessSignalExecution()
{
   if(!g_sig.valid) return;

   if(InpPopupAlert && g_sig.signal_id != g_lastAlertSignalId &&
      (g_sig.decision == "BUY" || g_sig.decision == "SELL"))
   {
      g_lastAlertSignalId = g_sig.signal_id;
      Alert(StringFormat("BitcoinAI %s %s | Keyakinan: %.1f%% | Entry: $%.2f | SL: $%.2f | TP2: $%.2f",
                         g_sig.symbol, g_sig.decision, g_sig.final_confidence,
                         g_sig.entry, g_sig.sl, g_sig.tp2));
   }

   if(InpExecutionMode == MODE_SIGNAL_ONLY)
   {
      g_lastStatusMsg = "Mode Signal-Only (Auto-Trade nonaktif)";
      return;
   }

   if(g_sig.signal_id == g_lastTradedSignalId)
   {
      g_lastStatusMsg = "Sinyal " + g_sig.signal_id + " sudah diproses";
      return;
   }

   long nowUtc = (long)TimeGMT();
   if(g_sig.epoch_utc > 0 && (nowUtc - g_sig.epoch_utc) > InpMaxSignalAgeSec)
   {
      g_lastStatusMsg = "Sinyal kadaluarsa (> " + IntegerToString(InpMaxSignalAgeSec) + "s)";
      return;
   }

   bool isManualApproved = (g_sig.manual_approved == 1);

   if(g_sig.decision == "CLOSE_ALL" && isManualApproved)
   {
      int closedCnt = CloseAllOwnPositions();
      g_lastTradedSignalId = g_sig.signal_id;
      g_lastStatusMsg = StringFormat("COMMANDER CLOSE_ALL: %d posisi ditutup", closedCnt);
      ReportExecutionToBridge(g_sig.signal_id, "CLOSED_BY_COMMANDER", 0, "CLOSE_ALL", 0.0, 0.0, 0.0, 0.0, g_lastStatusMsg);
      return;
   }

   if(g_sig.decision != "BUY" && g_sig.decision != "SELL")
   {
      g_lastStatusMsg = "Keputusan WAIT - menunggu konfirmasi BTC lebih kuat";
      return;
   }

   if(InpOnlyBuy && g_sig.decision != "BUY")
   {
      g_lastStatusMsg = "Filter Only BUY aktif - sinyal SELL dilewati";
      return;
   }
   if(InpOnlySell && g_sig.decision != "SELL")
   {
      g_lastStatusMsg = "Filter Only SELL aktif - sinyal BUY dilewati";
      return;
   }
   if(!InpAllowWeekend && IsWeekendUtc())
   {
      g_lastStatusMsg = "Weekend filter aktif (Sabtu/Minggu auto-trade jeda)";
      return;
   }

   if(!isManualApproved && InpRespectPyGate && g_sig.auto_trade_allowed == 0)
   {
      g_lastStatusMsg = "Ditahan Python: " + g_sig.blocked_reason;
      return;
   }

   if(!isManualApproved && g_sig.final_confidence < InpMinConfidence)
   {
      g_lastStatusMsg = StringFormat("Keyakinan %.1f%% < batas %.1f%%", g_sig.final_confidence, InpMinConfidence);
      return;
   }

   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double liveSpreadUsd = ask - bid;
   if(liveSpreadUsd > InpMaxSpreadUsd)
   {
      g_lastStatusMsg = StringFormat("Spread tinggi ($%.2f > $%.2f)", liveSpreadUsd, InpMaxSpreadUsd);
      return;
   }

   double balance = AccountInfoDouble(ACCOUNT_BALANCE);
   double todayPnL = GetTodayProfitLoss();
   double maxLossMoney = balance * (InpMaxDailyLossPct / 100.0);
   if(todayPnL <= -maxLossMoney)
   {
      g_lastStatusMsg = StringFormat("Batas Rugi Harian tercapai (%.2f USD)", todayPnL);
      return;
   }

   int coolMinLeft = 0;
   if(!isManualApproved && IsInSameDirectionSlCooldown(g_sig.decision, coolMinLeft))
   {
      g_lastStatusMsg = StringFormat("Cooldown pasca-SL %s (%dm lagi / tunggu ganti arah)", g_sig.decision, coolMinLeft);
      return;
   }

   if(InpCloseOnOpposite)
      CloseOppositePositions(g_sig.decision);

   int buys = 0, sells = 0;
   int totalOpen = CountOpenPositions(buys, sells);
   if(totalOpen >= InpMaxOpenPositions)
   {
      g_lastStatusMsg = StringFormat("Posisi aktif penuh (%d/%d)", totalOpen, InpMaxOpenPositions);
      return;
   }

   int digits = (int)SymbolInfoInteger(_Symbol, SYMBOL_DIGITS);
   double sl = 0.0, tp = 0.0;

   if(InpSlTpMode == SLTP_FIXED_USD)
   {
      if(g_sig.decision == "BUY")
      {
         sl = (InpStopLossUsd > 0.0) ? NormalizeDouble(ask - InpStopLossUsd, digits) : 0.0;
         tp = (InpTakeProfitUsd > 0.0) ? NormalizeDouble(ask + InpTakeProfitUsd, digits) : 0.0;
      }
      else
      {
         sl = (InpStopLossUsd > 0.0) ? NormalizeDouble(bid + InpStopLossUsd, digits) : 0.0;
         tp = (InpTakeProfitUsd > 0.0) ? NormalizeDouble(bid - InpTakeProfitUsd, digits) : 0.0;
      }
   }
   else
   {
      double chosenTP = g_sig.tp2;
      if(InpTpTarget == TP_TARGET_1) chosenTP = g_sig.tp1;
      else if(InpTpTarget == TP_TARGET_3) chosenTP = g_sig.tp3;
      sl = NormalizeDouble(g_sig.sl, digits);
      tp = NormalizeDouble(chosenTP, digits);
   }

   double slDist = 0.0;
   if(g_sig.decision == "BUY")
   {
      if(sl <= 0.0 || sl >= ask || tp <= ask)
      {
         g_lastStatusMsg = "Level SL/TP tidak valid terhadap Ask live BTC";
         return;
      }
      slDist = ask - sl;
   }
   else
   {
      if(sl <= 0.0 || sl <= bid || tp >= bid)
      {
         g_lastStatusMsg = "Level SL/TP tidak valid terhadap Bid live BTC";
         return;
      }
      slDist = bid - sl < 0.0 ? (sl - bid) : 0.0;
   }

   double lot = CalculateLotSize(slDist);
   string comment = InpOrderComment + (isManualApproved ? "|CMD|" : "|") + IntegerToString((int)MathRound(g_sig.final_confidence)) + "%";

   bool ok = false;
   if(g_sig.decision == "BUY")
      ok = g_trade.Buy(lot, _Symbol, ask, sl, tp, comment);
   else
      ok = g_trade.Sell(lot, _Symbol, bid, sl, tp, comment);

   if(ok && (g_trade.ResultRetcode() == TRADE_RETCODE_DONE || g_trade.ResultRetcode() == TRADE_RETCODE_PLACED))
   {
      g_lastTradedSignalId = g_sig.signal_id;
      ulong ticket = g_trade.ResultOrder();
      double fillP = g_trade.ResultPrice();
      g_lastStatusMsg = StringFormat("TEREKSEKUSI %s %.2f lot @ $%.2f (#%I64u)", g_sig.decision, lot, fillP, ticket);
      ReportExecutionToBridge(g_sig.signal_id, "EXECUTED", ticket, g_sig.decision, lot, fillP, sl, tp, "OK");
   }
   else
   {
      string errMsg = StringFormat("Order gagal retcode=%u (%s)", g_trade.ResultRetcode(), g_trade.ResultRetcodeDescription());
      g_lastStatusMsg = errMsg;
      ReportExecutionToBridge(g_sig.signal_id, "FAILED", 0, g_sig.decision, lot, 0.0, sl, tp, errMsg);
   }
}

//+------------------------------------------------------------------+
//| On-Chart Bitcoin HUD Dashboard                                   |
//+------------------------------------------------------------------+
void SetHudLabel(const string name, const string text, const int x, const int y,
                 const color clr, const int fontSize = 9, const bool bold = false)
{
   if(ObjectFind(0, name) < 0)
      ObjectCreate(0, name, OBJ_LABEL, 0, 0, 0);
   ObjectSetInteger(0, name, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, name, OBJPROP_XDISTANCE, x);
   ObjectSetInteger(0, name, OBJPROP_YDISTANCE, y);
   ObjectSetString(0, name, OBJPROP_FONT, bold ? "Consolas Bold" : "Consolas");
   ObjectSetInteger(0, name, OBJPROP_FONTSIZE, fontSize);
   ObjectSetInteger(0, name, OBJPROP_COLOR, clr);
   ObjectSetString(0, name, OBJPROP_TEXT, text);
}

void DrawDashboard()
{
   if(!InpShowDashboard) return;

   string bg = "BTCAI_HUD_BG";
   if(ObjectFind(0, bg) < 0)
      ObjectCreate(0, bg, OBJ_RECTANGLE_LABEL, 0, 0, 0);
   ObjectSetInteger(0, bg, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, bg, OBJPROP_XDISTANCE, 12);
   ObjectSetInteger(0, bg, OBJPROP_YDISTANCE, 24);
   ObjectSetInteger(0, bg, OBJPROP_XSIZE, 455);
   ObjectSetInteger(0, bg, OBJPROP_YSIZE, 362);
   ObjectSetInteger(0, bg, OBJPROP_BGCOLOR, C'16,18,26');
   ObjectSetInteger(0, bg, OBJPROP_BORDER_COLOR, C'247,147,26');
   ObjectSetInteger(0, bg, OBJPROP_BORDER_TYPE, BORDER_FLAT);

   int x = 24;
   int y = 34;
   int step = 18;

   SetHudLabel("BTCAI_TITLE", "BITCOIN AI MULTI-ROBOT + DERIVATIVES + NN", x, y, C'247,168,52', 10, true);
   y += 22;

   double liveSpread = SymbolInfoDouble(_Symbol, SYMBOL_ASK) - SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double previewSl  = (g_sig.valid && g_sig.atr > 0.0) ? (g_sig.atr * 1.45) : InpStopLossUsd;
   double nextLot    = CalculateLotSize(previewSl);
   string modeStr    = (InpExecutionMode == MODE_AUTO_TRADE) ? ((g_sig.control_mode == "COMMANDER") ? "COMMANDER" : "AUTO-TRADE") : "SIGNAL-ONLY";
   string lotMode    = InpUseRiskSizing ? StringFormat("Auto %.1f%%", InpRiskPercent) : "Fixed";
   SetHudLabel("BTCAI_META", StringFormat("Mode: %s | %s | Spread: $%.1f | Lot: %.2f (%s)",
               modeStr, g_lastChannelUsed, liveSpread, nextLot, lotMode), x, y, C'175,185,200', 8);
   y += step;

   if(!g_sig.valid)
   {
      SetHudLabel("BTCAI_DEC", "Menunggu sinyal BTC dari Python (jalankan main.py run)...", x, y + 10, clrOrange, 9, true);
      return;
   }

   color decClr = C'247,168,52';
   if(g_sig.decision == "BUY") decClr = clrLime;
   else if(g_sig.decision == "SELL") decClr = clrTomato;

   SetHudLabel("BTCAI_DEC", StringFormat("SINYAL: %s  |  KEYAKINAN: %.1f%%  (%s)",
               g_sig.decision, g_sig.final_confidence, g_sig.timeframe), x, y, decClr, 11, true);
   y += 22;

   SetHudLabel("BTCAI_PROBS", StringFormat("BUY: %.1f%% | SELL: %.1f%% | WAIT: %.1f%% | F&G: %d | Fund: %+.3f%%",
               g_sig.buy_confidence, g_sig.sell_confidence, g_sig.neutral_confidence,
               g_sig.fear_greed_index, g_sig.funding_rate_pct), x, y, clrWhite, 8);
   y += step;

   SetHudLabel("BTCAI_LVLS1", StringFormat("Entry: $%.0f | SL: $%.0f | ATR: $%.0f | Scale: %.0f%%",
               g_sig.entry, g_sig.sl, g_sig.atr, g_sig.risk_scale * 100.0), x, y, C'210,220,235', 9);
   y += step;

   SetHudLabel("BTCAI_LVLS2", StringFormat("TP1: $%.0f | TP2: $%.0f | TP3: $%.0f (RR 1:%.1f)",
               g_sig.tp1, g_sig.tp2, g_sig.tp3, g_sig.rr_tp2), x, y, C'130,230,175', 9);
   y += 22;

   SetHudLabel("BTCAI_R_HDR", "--- SKOR 9 ROBOT ANALISA BITCOIN ---", x, y, C'247,168,52', 8, true);
   y += step;
   SetHudLabel("BTCAI_R1", StringFormat("Teknikal/VWAP : %-4s (%+5.1f) | AI Ensemble : %-4s (%+5.1f)",
               g_sig.tech_dir, g_sig.tech_score, g_sig.nn_dir, g_sig.nn_score), x, y, clrWhite, 8);
   y += step;
   SetHudLabel("BTCAI_R2", StringFormat("S/R PriceAct  : %-4s (%+5.1f) | SMC Likuid  : %-4s (%+5.1f)",
               g_sig.sr_dir, g_sig.sr_score, g_sig.smc_dir, g_sig.smc_score), x, y, clrWhite, 8);
   y += step;
   SetHudLabel("BTCAI_R3", StringFormat("Derivatif     : %-4s (%+5.1f) | Korelasi/Mac: %-4s (%+5.1f)",
               g_sig.deriv_dir, g_sig.deriv_score, g_sig.macro_dir, g_sig.macro_score), x, y, clrWhite, 8);
   y += step;
   SetHudLabel("BTCAI_R4", StringFormat("Sentimen/F&G  : %-4s (%+5.1f) | Volatil 24/7: %-4s (%+5.1f)",
               g_sig.sent_dir, g_sig.sent_score, g_sig.vol_dir, g_sig.vol_score), x, y, clrWhite, 8);
   y += step;
   SetHudLabel("BTCAI_R5", StringFormat("Auditor Coach : %-4s (WALK-FORWARD AUDIT)",
               g_sig.audit_dir), x, y, C'165,215,195', 8);
   y += 22;

   double todayPnL = GetTodayProfitLoss();
   color pnlClr = (todayPnL >= 0.0) ? clrLime : clrTomato;
   SetHudLabel("BTCAI_PNL", StringFormat("P&L Hari Ini: %+.2f USD | ID: %s", todayPnL, g_sig.signal_id), x, y, pnlClr, 8);
   y += step;

   SetHudLabel("BTCAI_STAT", "Status: " + StringSubstr(g_lastStatusMsg, 0, 58), x, y, C'190,200,215', 8);
}

void ClearDashboard()
{
   int total = ObjectsTotal(0, 0, -1);
   for(int i = total - 1; i >= 0; i--)
   {
      string name = ObjectName(0, i, 0, -1);
      if(StringFind(name, "BTCAI_") == 0)
         ObjectDelete(0, name);
   }
}

void PollSignal()
{
   string json = "";
   bool ok = false;

   if(InpBridgeSource == BRIDGE_HTTP_ONLY)
   {
      ok = FetchFromHttp(json);
      if(ok) g_lastChannelUsed = "HTTP";
   }
   else if(InpBridgeSource == BRIDGE_COMMON_FILE_ONLY)
   {
      ok = FetchFromCommonFile(json);
      if(ok) g_lastChannelUsed = "FILE";
   }
   else
   {
      ok = FetchFromHttp(json);
      if(ok) g_lastChannelUsed = "HTTP";
      else
      {
         ok = FetchFromCommonFile(json);
         if(ok) g_lastChannelUsed = "FILE";
      }
   }

   if(!ok)
   {
      g_lastChannelUsed = "OFFLINE";
      g_lastStatusMsg = "Bridge tidak terjangkau (jalankan main.py run)";
      DrawDashboard();
      return;
   }

   SignalData parsed;
   if(ParseSignalJson(json, parsed))
   {
      g_sig = parsed;
      ProcessSignalExecution();
   }
   else
   {
      g_lastStatusMsg = "Format JSON sinyal BTC tidak valid";
   }

   DrawDashboard();
}

int OnInit()
{
   g_trade.SetExpertMagicNumber(InpMagicNumber);
   g_trade.SetTypeFilling(DetectFillingMode());
   g_trade.SetDeviationInPoints(50);

   g_sig.valid = false;
   EventSetTimer(MathMax(2, InpPollSeconds));
   PollSignal();

   Print("BitcoinAI_MasterBridge_EA initialized on ", _Symbol, " | Magic: ", InpMagicNumber);
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   EventKillTimer();
   ClearDashboard();
}

void OnTimer()
{
   PollSignal();
}

void OnTick()
{
   ManageOpenPositions();
}
//+------------------------------------------------------------------+
