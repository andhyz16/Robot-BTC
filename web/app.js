/* Interactive Frontend Controller for Bitcoin AI Trading Agent Room (BTCUSD) */

const SVG_PLANT = `<svg width="20" height="20" viewBox="0 0 24 24"><path d="M7 14h10l-1.5 7h-7z" fill="#c67d46" stroke="#613819" stroke-width="1.5"/><circle cx="12" cy="9" r="4.5" fill="#5da645"/><circle cx="8" cy="11" r="3" fill="#4b8d37"/><circle cx="16" cy="11" r="3" fill="#6eb854"/></svg>`;
const SVG_MUG = `<svg width="20" height="20" viewBox="0 0 24 24"><rect x="5" y="9" width="10" height="10" rx="2" fill="#f7931a" stroke="#6e3b09" stroke-width="1.5"/><path d="M15 11h2.5a2.5 2.5 0 0 1 0 5H15" fill="none" stroke="#6e3b09" stroke-width="1.6"/></svg>`;
const SVG_SCROLL = `<svg width="20" height="20" viewBox="0 0 24 24"><rect x="5" y="7" width="14" height="11" rx="2" fill="#f3dfb8" stroke="#8a6334" stroke-width="1.5"/><line x1="8" y1="11" x2="16" y2="11" stroke="#8a6334" stroke-width="1.5"/><line x1="8" y1="14" x2="14" y2="14" stroke="#8a6334" stroke-width="1.5"/></svg>`;
const SVG_BOLT = `<svg width="20" height="20" viewBox="0 0 24 24"><polygon points="13,3 5,14 11,14 10,21 19,10 13,10" fill="#ffb84d" stroke="#7c3e08" stroke-width="1.5" stroke-linejoin="round"/></svg>`;
const SVG_TIMER = `<svg width="20" height="20" viewBox="0 0 24 24"><circle cx="12" cy="13" r="6.5" fill="#f7d06b" stroke="#6e4b17" stroke-width="1.6"/><line x1="12" y1="13" x2="12" y2="9.5" stroke="#6e4b17" stroke-width="1.8" stroke-linecap="round"/><line x1="12" y1="13" x2="15" y2="13" stroke="#c0392b" stroke-width="1.6" stroke-linecap="round"/></svg>`;
const SVG_GLOBE = `<svg width="20" height="20" viewBox="0 0 24 24"><circle cx="12" cy="12" r="7" fill="#58a8c9" stroke="#23546b" stroke-width="1.5"/><ellipse cx="12" cy="12" rx="3.2" ry="7" fill="none" stroke="#d6f2ff" stroke-width="1.2"/><line x1="5" y1="12" x2="19" y2="12" stroke="#d6f2ff" stroke-width="1.2"/></svg>`;
const SVG_DIAMOND = `<svg width="20" height="20" viewBox="0 0 24 24"><polygon points="12,4 20,10 12,20 4,10" fill="#a78bfa" stroke="#432874" stroke-width="1.5"/><line x1="4" y1="10" x2="20" y2="10" stroke="#ede9fe" stroke-width="1.2"/></svg>`;
const SVG_CLIPBOARD = `<svg width="20" height="20" viewBox="0 0 24 24"><rect x="6" y="5" width="12" height="15" rx="2" fill="#e8f5e9" stroke="#265947" stroke-width="1.5"/><rect x="9" y="3" width="6" height="3.5" rx="1" fill="#4db690" stroke="#265947" stroke-width="1.2"/><polyline points="9,12 11,14 15,10" fill="none" stroke="#1e825a" stroke-width="1.8" stroke-linecap="round"/></svg>`;
const SVG_TARGET = `<svg width="20" height="20" viewBox="0 0 24 24"><circle cx="12" cy="12" r="7" fill="none" stroke="#c0392b" stroke-width="1.8"/><circle cx="12" cy="12" r="3.5" fill="none" stroke="#e6674a" stroke-width="1.6"/><circle cx="12" cy="12" r="1.4" fill="#c0392b"/></svg>`;

const AGENT_PERSONAS = {
  technical: {
    role: "BTC Market Analyst",
    deskLabel: "MTF Trend & VWAP",
    color: "#3aa0d8",
    hat: "VWAP",
    propLeft: SVG_MUG,
    propRight: SVG_PLANT,
  },
  neural_network: {
    role: "AI Quant Strategist",
    deskLabel: "HybridBTCNet + GBDT",
    color: "#5bb963",
    hat: "AI",
    propLeft: SVG_SCROLL,
    propRight: SVG_PLANT,
  },
  sr_price_action: {
    role: "S/R Price Sniper",
    deskLabel: "S/R Breakout & Reject",
    color: "#e6674a",
    hat: "S/R",
    propLeft: SVG_TARGET,
    propRight: SVG_PLANT,
  },
  smc_liquidity: {
    role: "Liquidation Hunter",
    deskLabel: "SMC / Sweep / $1k",
    color: "#8b6ad9",
    hat: "SMC",
    propLeft: SVG_DIAMOND,
    propRight: SVG_PLANT,
  },
  derivatives: {
    role: "Perpetuals Quant",
    deskLabel: "Funding / OI / Taker",
    color: "#f7931a",
    hat: "PERP",
    propLeft: SVG_BOLT,
    propRight: SVG_PLANT,
  },
  crypto_macro: {
    role: "Cross-Market Lead",
    deskLabel: "ETH / NDX / DXY / FOMC",
    color: "#39b5a6",
    hat: "MACRO",
    propLeft: SVG_GLOBE,
    propRight: SVG_PLANT,
  },
  sentiment_fng: {
    role: "Fear & Greed Scout",
    deskLabel: "F&G Index + Crypto NLP",
    color: "#e09b3e",
    hat: "F&G",
    propLeft: SVG_MUG,
    propRight: SVG_PLANT,
  },
  volatility_247: {
    role: "24/7 Risk Guard",
    deskLabel: "ETF / Weekend / Squeeze",
    color: "#e47b8c",
    hat: "24/7",
    propLeft: SVG_TIMER,
    propRight: SVG_PLANT,
  },
  performance_auditor: {
    role: "Performance Auditor",
    deskLabel: "Audit & Coach Desk",
    color: "#2ea889",
    hat: "AUDIT",
    propLeft: SVG_CLIPBOARD,
    propRight: SVG_PLANT,
  },
};

let currentDashboard = null;
let isScanning = false;

function fmtUsd(val, digits = 2) {
  if (val === null || val === undefined || isNaN(Number(val))) return "--";
  return "$" + Number(val).toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.add("hidden"), 3600);
}

function updateWallClock() {
  const now = new Date();
  const sec = now.getSeconds();
  const min = now.getMinutes() + sec / 60;
  const hr = (now.getHours() % 12) + min / 60;
  const hEl = document.getElementById("clock-hour");
  const mEl = document.getElementById("clock-min");
  const sEl = document.getElementById("clock-sec");
  if (hEl) hEl.style.transform = `rotate(${hr * 30}deg)`;
  if (mEl) mEl.style.transform = `rotate(${min * 6}deg)`;
  if (sEl) sEl.style.transform = `rotate(${sec * 6}deg)`;
}

function buildMiniSparkline(candles, strokeColor) {
  if (!candles || candles.length < 3) {
    return `<polyline points="4,28 24,22 44,25 64,15 84,18 104,10" fill="none" stroke="${strokeColor}" stroke-width="2" />`;
  }
  const closes = candles.slice(-24).map((c) => c.close);
  const min = Math.min(...closes);
  const max = Math.max(...closes);
  const span = Math.max(max - min, 0.01);
  const pts = closes
    .map((v, idx) => {
      const x = 4 + (idx / Math.max(closes.length - 1, 1)) * 98;
      const y = 32 - ((v - min) / span) * 26;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  return `<polyline points="${pts}" fill="none" stroke="${strokeColor}" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" />`;
}

function renderWallChart(candles, signal) {
  const lineEl = document.getElementById("wall-chart-line");
  const areaEl = document.getElementById("wall-chart-area");
  const lowEl = document.getElementById("wall-chart-low");
  const highEl = document.getElementById("wall-chart-high");
  const tfEl = document.getElementById("wall-chart-tf");
  if (signal && tfEl) tfEl.textContent = signal.timeframe || "M15";

  if (!candles || candles.length < 3) return;
  const slice = candles.slice(-40);
  const closes = slice.map((c) => c.close);
  const min = Math.min(...closes);
  const max = Math.max(...closes);
  const span = Math.max(max - min, 0.01);

  lowEl.textContent = `L: $${Math.round(min).toLocaleString("en-US")}`;
  highEl.textContent = `H: $${Math.round(max).toLocaleString("en-US")}`;

  const coords = closes.map((v, i) => {
    const x = 6 + (i / Math.max(closes.length - 1, 1)) * 168;
    const y = 98 - ((v - min) / span) * 82;
    return [x, y];
  });

  const pts = coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  lineEl.setAttribute("points", pts);

  const areaPath =
    `M ${coords[0][0].toFixed(1)},104 ` +
    coords.map(([x, y]) => `L ${x.toFixed(1)},${y.toFixed(1)}`).join(" ") +
    ` L ${coords[coords.length - 1][0].toFixed(1)},104 Z`;
  areaEl.setAttribute("d", areaPath);

  const isUp = closes[closes.length - 1] >= closes[0];
  lineEl.setAttribute("stroke", isUp ? "#228b4e" : "#c0392b");
}

function createAgentStationElement(vote, candles) {
  const persona = AGENT_PERSONAS[vote.robot_name] || {
    role: vote.display_name,
    deskLabel: vote.robot_name,
    color: "#7a95b8",
    hat: "BTC",
    propLeft: SVG_MUG,
    propRight: SVG_PLANT,
  };

  const station = document.createElement("div");
  station.className = "agent-station" + (!vote.available ? " is-offline" : "") + (isScanning ? " scanning" : "");

  let pillClass = "vote-wait";
  let pillText = "at workstation";
  let lineColor = "#68d391";

  if (!vote.available) {
    pillText = "offline / standby";
    lineColor = "#8a9aa6";
  } else if (vote.veto_trade) {
    pillClass = "vote-veto";
    pillText = "⚠ VETO AKTIF";
    lineColor = "#ff7666";
  } else if (vote.direction === "BUY") {
    pillClass = "vote-buy";
    pillText = `BUY • ${Number(vote.confidence).toFixed(0)}%`;
    lineColor = "#4ee38d";
  } else if (vote.direction === "SELL") {
    pillClass = "vote-sell";
    pillText = `SELL • ${Number(vote.confidence).toFixed(0)}%`;
    lineColor = "#ff786b";
  } else {
    pillClass = "vote-wait";
    pillText = `WAIT • ${Number(vote.confidence).toFixed(0)}%`;
    lineColor = "#f7b944";
  }

  const scorePct = (Number(vote.score || 0) * 100).toFixed(0);
  const signedScore = Number(scorePct) >= 0 ? `+${scorePct}` : `${scorePct}`;

  station.innerHTML = `
    <div class="agent-name-tag">${persona.role}</div>
    <div class="agent-status-pill ${pillClass}">
      <span class="status-dot"></span>
      <span>${pillText}</span>
    </div>
    <div class="agent-actor-row">
      <div class="agent-chair"></div>
      <div class="agent-avatar" style="background: ${persona.color}">
        <span class="avatar-badge">${persona.hat}</span>
        <div class="avatar-eyes"><span></span><span></span></div>
        <div class="avatar-cheeks"><span></span><span></span></div>
      </div>
    </div>
    <div class="agent-desk">
      <div class="desk-surface-items">
        <span class="desk-prop">${persona.propLeft}</span>
        <div class="desk-monitor">
          <svg viewBox="0 0 106 36" preserveAspectRatio="none">
            ${buildMiniSparkline(candles, lineColor)}
          </svg>
        </div>
        <span class="desk-prop">${persona.propRight}</span>
      </div>
      <div class="desk-plaque">
        <span>${persona.deskLabel}</span>
        <span class="desk-score-chip">${vote.available ? signedScore : "NA"}</span>
      </div>
    </div>
  `;

  station.addEventListener("click", () => openAgentModal(vote, persona));
  return station;
}

function renderDesks(signal, candles) {
  const colLeft = document.getElementById("desk-col-left");
  const colRight = document.getElementById("desk-col-right");
  colLeft.innerHTML = "";
  colRight.innerHTML = "";

  const votes = (signal && signal.votes) || [];
  const half = Math.ceil(votes.length / 2);

  votes.forEach((v, idx) => {
    const el = createAgentStationElement(v, candles);
    if (idx < half) colLeft.appendChild(el);
    else colRight.appendChild(el);
  });
}

function renderDashboard(data) {
  currentDashboard = data;
  const sig = data.signal;
  const candles = data.candles || [];

  const modeLbl = document.getElementById("btn-mode-label");
  if (modeLbl && data.trading_mode) {
    const labels = { scalping: "Scalping M5", intraday: "Intraday M15", swing: "Swing H1" };
    modeLbl.textContent = labels[data.trading_mode] || "Intraday M15";
  }

  if (sig) {
    document.getElementById("hdr-price").textContent = fmtUsd(sig.current_price, 2);
    const hdrDec = document.getElementById("hdr-decision");
    hdrDec.textContent = sig.decision;
    hdrDec.className = sig.decision === "BUY" ? "badge-buy" : sig.decision === "SELL" ? "badge-sell" : "badge-wait";
    document.getElementById("hdr-confidence").textContent = `${Number(sig.final_confidence).toFixed(1)}%`;
    document.getElementById("hdr-source").textContent = sig.data_source || "--";

    const fundEl = document.getElementById("hdr-funding");
    if (fundEl) {
      fundEl.textContent =
        sig.funding_rate_pct !== null && sig.funding_rate_pct !== undefined
          ? `${sig.funding_rate_pct >= 0 ? "+" : ""}${Number(sig.funding_rate_pct).toFixed(4)}%`
          : "N/A";
    }
    const fngEl = document.getElementById("hdr-fng");
    if (fngEl) {
      fngEl.textContent =
        sig.fear_greed_index !== null && sig.fear_greed_index !== undefined
          ? `${sig.fear_greed_index} • ${(sig.fear_greed_label || "").split(" ")[0]}`
          : "N/A";
    }

    const tblDec = document.getElementById("tbl-decision");
    tblDec.textContent = sig.decision;
    tblDec.className = "table-decision-badge " + (sig.decision === "BUY" ? "buy" : sig.decision === "SELL" ? "sell" : "");
    document.getElementById("tbl-conf").textContent = `${Number(sig.final_confidence).toFixed(1)}%`;
    document.getElementById("tbl-probs").textContent =
      `B ${sig.buy_confidence.toFixed(0)}% • S ${sig.sell_confidence.toFixed(0)}% • W ${sig.neutral_confidence.toFixed(0)}%`;

    const autoEl = document.getElementById("tbl-auto");
    if (sig.auto_trade_allowed) {
      autoEl.textContent = "AUTO-TRADE MT5 AKTIF";
      autoEl.className = "table-auto-pill active";
    } else {
      autoEl.textContent = "MT5 DITAHAN / WAIT";
      autoEl.className = "table-auto-pill";
    }

    const rug = document.getElementById("consensus-rug");
    rug.classList.remove("glow-buy", "glow-sell");
    if (sig.decision === "BUY") rug.classList.add("glow-buy");
    if (sig.decision === "SELL") rug.classList.add("glow-sell");

    const rl = sig.risk_levels;
    if (rl && (sig.decision === "BUY" || sig.decision === "SELL")) {
      document.getElementById("tkt-entry").textContent = fmtUsd(rl.entry, 0);
      document.getElementById("tkt-sl").textContent = `${fmtUsd(rl.stop_loss, 0)} (${rl.sl_pct}%)`;
      document.getElementById("tkt-rr").textContent = `$${Math.round(rl.atr_value)} / 1:${rl.tp2_rr.toFixed(1)}`;
      document.getElementById("tkt-tp1").textContent = fmtUsd(rl.tp1, 0);
      document.getElementById("tkt-tp2").textContent = fmtUsd(rl.tp2, 0);
      document.getElementById("tkt-tp3").textContent = fmtUsd(rl.tp3, 0);
    } else if (rl) {
      document.getElementById("tkt-entry").textContent = fmtUsd(rl.entry, 0);
      document.getElementById("tkt-sl").textContent = "WAIT";
      document.getElementById("tkt-rr").textContent = `ATR $${Math.round(rl.atr_value)}`;
      document.getElementById("tkt-tp1").textContent = `S ${fmtUsd(rl.support_level, 0)}`;
      document.getElementById("tkt-tp2").textContent = `Lot ${Math.round((rl.suggested_risk_scale || 1) * 100)}%`;
      document.getElementById("tkt-tp3").textContent = `R ${fmtUsd(rl.resistance_level, 0)}`;
    }

    document.getElementById("bar-buy").style.width = `${sig.buy_confidence}%`;
    document.getElementById("bar-wait").style.width = `${sig.neutral_confidence}%`;
    document.getElementById("bar-sell").style.width = `${sig.sell_confidence}%`;
    document.getElementById("tkt-note").textContent = sig.summary_text || "";

    document.getElementById("office-status-plaque").textContent =
      `BITCOIN AGENT ROOM • ${sig.decision} (${sig.final_confidence.toFixed(1)}%)`;

    const chiefSpeech = document.getElementById("chief-speech");
    const chiefAvatar = document.getElementById("chief-avatar");
    if (chiefSpeech && chiefAvatar) {
      chiefAvatar.classList.remove("boss-buy", "boss-sell");
      if (sig.decision === "BUY") {
        chiefAvatar.classList.add("boss-buy");
        chiefSpeech.textContent = sig.auto_trade_allowed
          ? `Keputusan: LONG BTC ${sig.final_confidence.toFixed(1)}% — Eksekusi MT5 AKTIF!`
          : `Bias LONG ${sig.final_confidence.toFixed(1)}% — Ditahan: ${sig.blocked_reason || "Filter risiko"}`;
      } else if (sig.decision === "SELL") {
        chiefAvatar.classList.add("boss-sell");
        chiefSpeech.textContent = sig.auto_trade_allowed
          ? `Keputusan: SHORT BTC ${sig.final_confidence.toFixed(1)}% — Eksekusi MT5 AKTIF!`
          : `Bias SHORT ${sig.final_confidence.toFixed(1)}% — Ditahan: ${sig.blocked_reason || "Filter risiko"}`;
      } else {
        const buys = (sig.votes || []).filter((v) => v.available && v.direction === "BUY").length;
        const sells = (sig.votes || []).filter((v) => v.available && v.direction === "SELL").length;
        if (buys > 0 && sells > 0) {
          chiefSpeech.textContent = `Tahan dulu (WAIT): ${buys} agen BUY vs ${sells} agen SELL masih bentrok.`;
        } else {
          chiefSpeech.textContent = `Pantau BTC (WAIT ${sig.final_confidence.toFixed(0)}%) — tunggu konfirmasi ≥ ${data.auto_trade_min_confidence || 62}%.`;
        }
      }
    }

    const tvPrice = document.getElementById("tv-mt5-price");
    const tvSpread = document.getElementById("tv-mt5-spread");
    if (tvPrice) tvPrice.textContent = fmtUsd(sig.current_price, 2);
    if (tvSpread) tvSpread.textContent = fmtUsd(sig.spread_usd || 0, 2);

    document.getElementById("mt5-gate-status").textContent = sig.auto_trade_allowed
      ? "SIAP EKSEKUSI"
      : sig.blocked_reason || "Menunggu";
    document.getElementById("last-updated-ts").textContent = new Date(sig.timestamp_utc).toLocaleTimeString("id-ID");

    renderDesks(sig, candles);
    renderWallChart(candles, sig);
  }

  const nn = data.nn_metrics || {};
  document.getElementById("nn-status").textContent = data.nn_ready ? "Aktif (Siap Prediksi)" : "Belum Dilatih";
  document.getElementById("nn-val-acc").textContent = nn.val_accuracy_pct ? `${nn.val_accuracy_pct}%` : "--";
  document.getElementById("nn-dir-acc").textContent = nn.directional_accuracy_pct ? `${nn.directional_accuracy_pct}%` : "--";
  document.getElementById("nn-source").textContent = nn.data_source || "--";

  if (data.bridge_info) {
    document.getElementById("mt5-http-url").textContent = data.bridge_info.http_url;
    document.getElementById("mt5-common-file").textContent = data.bridge_info.common_file;
  }

  const histEl = document.getElementById("signal-history-list");
  const hist = data.history || [];
  if (hist.length === 0) {
    histEl.innerHTML = `<div class="muted">Belum ada riwayat sinyal BTC.</div>`;
  } else {
    histEl.innerHTML = hist
      .slice(0, 8)
      .map((item) => {
        const cls = item.decision === "BUY" ? "txt-green" : item.decision === "SELL" ? "txt-red" : "";
        const t = new Date(item.timestamp_utc).toLocaleTimeString("id-ID");
        return `
          <div class="history-item">
            <span><strong>${t}</strong> • ${item.symbol} (${item.timeframe})</span>
            <strong class="${cls}">${item.decision} ${Number(item.final_confidence).toFixed(1)}% @ ${fmtUsd(item.current_price, 0)}</strong>
          </div>
        `;
      })
      .join("");
  }
}

function openAgentModal(vote, persona) {
  document.getElementById("modal-title").textContent = `${persona.role} — ${vote.display_name}`;
  document.getElementById("modal-subtitle").textContent =
    `Arah: ${vote.direction} | Keyakinan: ${vote.confidence.toFixed(1)}% | Skor: ${(vote.score * 100).toFixed(1)}`;
  const av = document.getElementById("modal-avatar");
  av.style.background = persona.color;
  av.textContent = persona.hat;

  const detailsJson = JSON.stringify(vote.details || {}, null, 2);
  document.getElementById("modal-body").innerHTML = `
    <p><strong>Ringkasan:</strong> ${vote.summary || "-"}</p>
    <p><strong>Probabilitas:</strong> BUY ${(vote.buy_prob * 100).toFixed(1)}% | SELL ${(vote.sell_prob * 100).toFixed(1)}% | WAIT ${(vote.neutral_prob * 100).toFixed(1)}%</p>
    ${vote.veto_trade ? `<p class="txt-red"><strong>⚠ Veto Aktif:</strong> ${vote.veto_reason}</p>` : ""}
    <h4>Detail Teknis</h4>
    <pre>${detailsJson}</pre>
  `;
  document.getElementById("agent-modal").classList.remove("hidden");
}

function openConsensusModal() {
  if (!currentDashboard || !currentDashboard.signal) return;
  const sig = currentDashboard.signal;
  document.getElementById("modal-title").textContent = `Kepala Robot Bitcoin — ${sig.symbol}`;
  document.getElementById("modal-subtitle").textContent =
    `Mode: ${(currentDashboard.trading_mode || "intraday").toUpperCase()} (${sig.timeframe}) • ID: ${sig.signal_id}`;
  const av = document.getElementById("modal-avatar");
  av.style.background = "#f7931a";
  av.textContent = "₿";

  const voteLines = (sig.votes || [])
    .map(
      (v) =>
        `<li><strong>${v.display_name}</strong>: ${v.available ? `${v.direction} (${Number(v.confidence).toFixed(0)}%)` : "OFFLINE"} — ${v.summary || ""}</li>`
    )
    .join("");

  document.getElementById("modal-body").innerHTML = `
    <p><strong>Keputusan Kepala Robot:</strong> ${sig.decision} (Keyakinan ${sig.final_confidence.toFixed(1)}%)</p>
    <p><strong>Probabilitas:</strong> BUY ${sig.buy_confidence.toFixed(1)}% | SELL ${sig.sell_confidence.toFixed(1)}% | WAIT ${sig.neutral_confidence.toFixed(1)}%</p>
    <p><strong>Ringkasan:</strong> ${sig.summary_text}</p>
    <p><strong>Status MT5:</strong> ${sig.auto_trade_allowed ? "SIAP AUTO-TRADE" : "DITAHAN: " + (sig.blocked_reason || "-")}</p>
    <h4>Hasil Rapat 9 Robot Bitcoin</h4>
    <ul style="padding-left:18px;font-size:12px;line-height:1.5">${voteLines}</ul>
    <h4>Level Risiko (Entry / SL / TP)</h4>
    <pre>${JSON.stringify(sig.risk_levels || {}, null, 2)}</pre>
  `;
  document.getElementById("agent-modal").classList.remove("hidden");
}

function openRobotsModal() {
  if (!currentDashboard) return;
  const list = document.getElementById("robots-config-list");
  const robots = currentDashboard.robot_configs || [];
  list.innerHTML = robots
    .map(
      (r) => `
      <div class="robot-cfg-row">
        <input type="checkbox" class="rcfg-enabled" data-name="${r.name}" ${r.enabled ? "checked" : ""} />
        <div>
          <strong>${r.display_name}</strong>
          <div class="muted">${r.name}</div>
        </div>
        <div>
          <label class="muted">Bobot:</label>
          <input type="number" class="rcfg-weight" data-name="${r.name}" min="0.00" max="1.0" step="0.02" value="${Number(r.weight).toFixed(2)}" style="width:68px" />
        </div>
      </div>
    `
    )
    .join("");
  document.getElementById("robots-modal").classList.remove("hidden");
}

async function fetchDashboard() {
  try {
    const resp = await fetch("/api/v1/dashboard");
    if (!resp.ok) return;
    const data = await resp.json();
    renderDashboard(data);
  } catch (err) {
    console.error("Dashboard poll error:", err);
  }
}

async function triggerScan() {
  const btn = document.getElementById("btn-scan");
  btn.disabled = true;
  isScanning = true;
  document.querySelectorAll(".agent-station").forEach((el) => el.classList.add("scanning"));
  document.getElementById("office-status-plaque").textContent = "8 AGEN BITCOIN SEDANG MENGANALISA...";

  try {
    const resp = await fetch("/api/v1/dashboard/scan", { method: "POST" });
    const data = await resp.json();
    isScanning = false;
    renderDashboard(data);
    showToast(`Analisa BTC selesai: ${data.signal.decision} (${data.signal.final_confidence.toFixed(1)}%)`);
  } catch (err) {
    isScanning = false;
    showToast("Gagal menjalankan scan pasar BTC.");
  } finally {
    btn.disabled = false;
  }
}

async function triggerTrain() {
  const btn = document.getElementById("btn-train");
  const banner = document.getElementById("train-progress-banner");
  btn.disabled = true;
  banner.textContent = "⏳ Sedang melatih PyTorch HybridBitcoinNet + GBDT di CPU lokal...";
  banner.classList.remove("hidden");

  try {
    const resp = await fetch("/api/v1/dashboard/train", { method: "POST" });
    const res = await resp.json();
    showToast(res.message || "Training AI Ensemble BTC dimulai...");
    const poll = setInterval(async () => {
      const sr = await fetch("/api/v1/dashboard/train/status");
      const st = await sr.json();
      if (!st.running) {
        clearInterval(poll);
        btn.disabled = false;
        if (st.error) {
          banner.textContent = `❌ Training gagal: ${st.error}`;
        } else {
          banner.textContent = `✅ Training BTC selesai! Dir-Acc: ${st.last_result?.training?.directional_accuracy_pct ?? "--"}% | Winrate BT: ${st.last_result?.backtest?.win_rate_pct ?? "--"}%`;
          await fetchDashboard();
        }
      }
    }, 2500);
  } catch (err) {
    btn.disabled = false;
    banner.textContent = "❌ Gagal memulai training.";
  }
}

async function triggerTelegram() {
  try {
    const resp = await fetch("/api/v1/dashboard/telegram", { method: "POST" });
    const res = await resp.json();
    showToast(res.sent ? "✅ Sinyal BTC dikirim ke Telegram!" : `ℹ ${res.message}`);
  } catch (err) {
    showToast("Gagal mengirim ke Telegram.");
  }
}

async function saveRobotConfigs() {
  const items = [];
  document.querySelectorAll(".rcfg-enabled").forEach((chk) => {
    const name = chk.dataset.name;
    const wInput = document.querySelector(`.rcfg-weight[data-name="${name}"]`);
    items.push({
      name,
      enabled: chk.checked,
      weight: parseFloat(wInput.value) || 0.0,
    });
  });

  try {
    const resp = await fetch("/api/v1/dashboard/robots", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ robots: items }),
    });
    const data = await resp.json();
    document.getElementById("robots-modal").classList.add("hidden");
    renderDashboard(data);
    showToast("✅ Konfigurasi 8 robot BTC diperbarui & analisa dijalankan ulang!");
  } catch (err) {
    showToast("Gagal menyimpan konfigurasi robot.");
  }
}

async function toggleTradingMode() {
  const cur = (currentDashboard && currentDashboard.trading_mode) || "intraday";
  const cycle = { scalping: "intraday", intraday: "swing", swing: "scalping" };
  const next = cycle[cur] || "intraday";
  const btn = document.getElementById("btn-mode");
  btn.disabled = true;
  try {
    const resp = await fetch("/api/v1/dashboard/mode", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: next }),
    });
    const data = await resp.json();
    renderDashboard(data);
    showToast(`Mode BTC: ${next.toUpperCase()} (${data.timeframes}, scan ${data.scan_interval_seconds}s)`);
  } catch (err) {
    showToast("Gagal mengganti mode trading.");
  } finally {
    btn.disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  updateWallClock();
  setInterval(updateWallClock, 1000);

  document.getElementById("btn-mode").addEventListener("click", toggleTradingMode);
  document.getElementById("btn-scan").addEventListener("click", triggerScan);
  document.getElementById("btn-train").addEventListener("click", triggerTrain);
  document.getElementById("btn-telegram").addEventListener("click", triggerTelegram);
  document.getElementById("btn-robots").addEventListener("click", openRobotsModal);
  document.getElementById("round-table").addEventListener("click", openConsensusModal);
  const chiefEl = document.getElementById("chief-boss");
  if (chiefEl) chiefEl.addEventListener("click", openConsensusModal);

  document.querySelectorAll(".tv-tf-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tv-tf-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const iv = btn.dataset.iv || "15";
      const iframe = document.getElementById("tv-iframe");
      if (iframe) {
        iframe.src = `https://s.tradingview.com/widgetembed/?symbol=BINANCE%3ABTCUSDT&interval=${iv}&hidesidetoolbar=0&symboledit=1&saveimage=0&toolbarbg=f5ecdc&studies=%5B%22MASimple%40tv-basicstudies%22%2C%22RSI%40tv-basicstudies%22%5D&theme=light&style=1&timezone=Asia%2FJakarta&locale=id`;
      }
    });
  });

  const tvToggle = document.getElementById("btn-toggle-tv");
  const tvWrap = document.getElementById("tv-frame-wrap");
  if (tvToggle && tvWrap) {
    tvToggle.addEventListener("click", () => {
      const hidden = tvWrap.classList.toggle("hidden");
      tvToggle.textContent = hidden ? "Tampilkan Chart" : "Sembunyikan Chart";
    });
  }

  document.getElementById("modal-close").addEventListener("click", () => {
    document.getElementById("agent-modal").classList.add("hidden");
  });
  document.getElementById("robots-modal-close").addEventListener("click", () => {
    document.getElementById("robots-modal").classList.add("hidden");
  });
  document.getElementById("btn-save-robots").addEventListener("click", saveRobotConfigs);

  fetchDashboard();
  setInterval(fetchDashboard, 10000);
});
