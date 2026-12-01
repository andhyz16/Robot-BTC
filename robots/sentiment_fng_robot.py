"""Robot 6: Bitcoin Sentiment NLP (Crypto RSS Feeds) + Alternative.me Crypto Fear & Greed Index."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

import feedparser
import numpy as np
import requests

from core.models import MarketContext, RobotVote
from robots.base import BaseRobot

logger = logging.getLogger(__name__)

CRYPTO_RSS_FEEDS = [
    "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "https://cointelegraph.com/rss/tag/bitcoin",
    "https://feeds.finance.yahoo.com/rss/2.0/headline?s=BTC-USD&region=US&lang=en-US",
    "https://news.google.com/rss/search?q=bitcoin+OR+BTC+ETF+OR+BlackRock+crypto&hl=en-US&gl=US&ceid=US:en",
]

FEAR_GREED_URL = "https://api.alternative.me/fng/?limit=7"

# Bitcoin-specific weighted sentiment lexicon (+ = Bullish BTC, - = Bearish BTC)
BTC_BULLISH_PHRASES: Dict[str, float] = {
    "etf inflow": 1.5,
    "spot etf": 1.2,
    "blackrock": 1.1,
    "fidelity": 0.9,
    "microstrategy": 1.1,
    "strategy buys": 1.3,
    "strategic bitcoin reserve": 1.5,
    "bitcoin reserve": 1.3,
    "whale accumulation": 1.3,
    "whales accumulate": 1.3,
    "institutional adoption": 1.2,
    "institutional demand": 1.2,
    "short squeeze": 1.2,
    "supply shock": 1.2,
    "halving": 1.0,
    "rate cut": 1.2,
    "dovish": 1.1,
    "dollar weakens": 1.0,
    "all-time high": 1.1,
    "record high": 1.0,
    "bitcoin surges": 1.0,
    "bitcoin rallies": 1.0,
    "bitcoin jumps": 0.95,
    "bitcoin climbs": 0.85,
    "bitcoin rises": 0.75,
    "btc surges": 1.0,
    "btc breakout": 1.0,
    "breakout": 0.8,
    "bullish": 0.8,
    "etf approval": 1.4,
    "inflows": 0.9,
}

BTC_BEARISH_PHRASES: Dict[str, float] = {
    "etf outflow": -1.5,
    "outflows": -1.0,
    "sec lawsuit": -1.3,
    "regulatory crackdown": -1.3,
    "crypto crackdown": -1.2,
    "ban crypto": -1.4,
    "exchange hack": -1.5,
    "hacked": -1.3,
    "exploit": -1.1,
    "mt. gox": -1.1,
    "mt gox": -1.1,
    "whale dump": -1.3,
    "sell-off": -1.0,
    "selloff": -1.0,
    "liquidation cascade": -1.4,
    "liquidations": -0.95,
    "capitulation": -1.0,
    "bankruptcy": -1.3,
    "insolvency": -1.3,
    "delisting": -1.0,
    "rate hike": -1.2,
    "hawkish": -1.1,
    "stronger dollar": -0.95,
    "bitcoin plunges": -1.2,
    "bitcoin tumbles": -1.1,
    "bitcoin crashes": -1.3,
    "bitcoin drops": -0.95,
    "bitcoin falls": -0.9,
    "bitcoin slides": -0.9,
    "btc drops": -0.95,
    "bearish": -0.8,
    "fud": -0.65,
}

NEGATIONS = ("not ", "no ", "unlikely ", "fades", "eases", "dismisses ")


def score_headline_for_btc(text: str) -> float:
    low = re.sub(r"\s+", " ", text.lower()).strip()
    total = 0.0
    hits = 0

    for phrase, weight in BTC_BULLISH_PHRASES.items():
        if phrase in low:
            total += weight
            hits += 1
    for phrase, weight in BTC_BEARISH_PHRASES.items():
        if phrase in low:
            total += weight
            hits += 1

    if hits == 0:
        return 0.0

    if any(neg in low for neg in NEGATIONS):
        total *= 0.45

    return max(-1.0, min(1.0, total / max(hits, 1.2)))


class SentimentFearGreedRobot(BaseRobot):
    """Combines Crypto Fear & Greed Index (Alternative.me) with local Bitcoin RSS NLP sentiment."""

    name = "sentiment_fng"
    display_name = "Robot Sentimen & Fear/Greed"

    def __init__(self, config):
        super().__init__(config)
        self._cache_headlines: List[str] = []
        self._cache_rss_time: Optional[datetime] = None
        self._cache_fng: Optional[Dict[str, Any]] = None
        self._cache_fng_time: Optional[datetime] = None

    def _fetch_fear_greed(self, allow_network: bool) -> Optional[Dict[str, Any]]:
        now = datetime.now(timezone.utc)
        if self._cache_fng and self._cache_fng_time and (now - self._cache_fng_time) < timedelta(minutes=30):
            return self._cache_fng

        if not allow_network:
            return {
                "value": 58,
                "classification": "Greed (Demo)",
                "delta_7d": 4,
                "source": "synthetic_demo",
            }

        try:
            resp = requests.get(FEAR_GREED_URL, timeout=6, headers={"User-Agent": "BitcoinAI-TradingBot/1.0"})
            if resp.status_code == 200:
                payload = resp.json()
                items = payload.get("data", [])
                if items:
                    val = int(items[0].get("value", 50))
                    cls = str(items[0].get("value_classification", "Neutral"))
                    old_val = int(items[-1].get("value", val))
                    result = {
                        "value": val,
                        "classification": cls,
                        "delta_7d": val - old_val,
                        "source": "alternative.me",
                    }
                    self._cache_fng = result
                    self._cache_fng_time = now
                    return result
        except Exception as exc:
            logger.debug("Fear & Greed API error: %s", exc)
        return None

    def _fetch_headlines(self, allow_network: bool) -> Tuple[List[str], bool]:
        now = datetime.now(timezone.utc)
        if self._cache_rss_time and (now - self._cache_rss_time) < timedelta(minutes=15) and self._cache_headlines:
            return self._cache_headlines, True
        if not allow_network:
            return [], False

        headlines: List[str] = []
        for url in CRYPTO_RSS_FEEDS:
            try:
                resp = requests.get(url, timeout=6, headers={"User-Agent": "BitcoinAI-TradingBot/1.0"})
                if resp.status_code != 200:
                    continue
                parsed = feedparser.parse(resp.content)
                for entry in parsed.entries[:12]:
                    title = str(entry.get("title", "")).strip()
                    if title and title not in headlines:
                        headlines.append(title)
            except Exception as exc:
                logger.debug("Crypto RSS fetch error (%s): %s", url, exc)

        if headlines:
            self._cache_headlines = headlines[:30]
            self._cache_rss_time = now
            return self._cache_headlines, True
        return [], False

    def _score_fear_greed(self, value: int, delta_7d: int) -> Tuple[float, str]:
        """
        Crypto Fear & Greed interpretation:
          - Extreme Fear (<= 20): Contrarian accumulation zone (+0.55)
          - Extreme Greed (>= 84): Blow-off top / overheated retail warning (-0.50)
          - Healthy Bullish Momentum (55..78): Trend tailwind (+0.30)
          - Bearish / Fearful Drift (21..44): Caution / bearish tilt (-0.25)
        """
        if value <= 20:
            base = +0.55
            note = "EXTREME_FEAR_ACCUMULATION"
        elif value >= 84:
            base = -0.50
            note = "EXTREME_GREED_OVERHEATED"
        elif 55 <= value <= 78:
            base = +0.30
            note = "HEALTHY_GREED_TREND"
        elif 21 <= value <= 44:
            base = -0.25
            note = "FEAR_PRESSURE"
        else:
            base = 0.0
            note = "NEUTRAL"

        momentum_adj = float(np.clip(delta_7d / 35.0, -0.25, 0.25))
        return float(np.clip(base + momentum_adj, -1.0, 1.0)), note

    def analyze(self, context: MarketContext) -> RobotVote:
        allow_net = context.data_source != "synthetic_demo"
        fng = self._fetch_fear_greed(allow_network=allow_net)
        headlines, rss_ok = self._fetch_headlines(allow_network=allow_net)

        if fng is None and not rss_ok:
            return self.build_vote(
                score=0.0,
                strength=0.25,
                available=False,
                summary="Feed berita kripto & Fear/Greed tidak terjangkau.",
                details={"headline_count": 0},
            )

        fng_score = 0.0
        fng_note = "NA"
        fng_val = None
        fng_label = ""
        if fng is not None:
            fng_val = int(fng["value"])
            fng_label = str(fng["classification"])
            fng_score, fng_note = self._score_fear_greed(fng_val, int(fng.get("delta_7d", 0)))

        rss_score = 0.0
        scored_headlines: List[Tuple[str, float]] = []
        for h in headlines:
            sc = score_headline_for_btc(h)
            if abs(sc) > 0.05:
                scored_headlines.append((h, sc))

        if scored_headlines:
            rss_score = sum(s for _, s in scored_headlines) / len(scored_headlines)

        if fng is not None and scored_headlines:
            final_score = float(np.clip(0.55 * rss_score + 0.45 * fng_score, -1.0, 1.0))
            strength = min(0.95, 0.55 + 0.06 * len(scored_headlines))
        elif scored_headlines:
            final_score = float(np.clip(rss_score, -1.0, 1.0))
            strength = min(0.90, 0.45 + 0.07 * len(scored_headlines))
        else:
            final_score = float(np.clip(fng_score, -1.0, 1.0))
            strength = 0.60

        bull_cnt = sum(1 for _, s in scored_headlines if s > 0)
        bear_cnt = sum(1 for _, s in scored_headlines if s < 0)

        parts = []
        if fng_val is not None:
            parts.append(f"Fear & Greed {fng_val}/100 ({fng_label})")
        if headlines:
            tone = "Bullish" if rss_score > 0.12 else ("Bearish" if rss_score < -0.12 else "Netral")
            parts.append(f"Berita {tone} ({bull_cnt}+ / {bear_cnt}- dari {len(headlines)})")
        else:
            parts.append("RSS offline")

        return self.build_vote(
            score=final_score,
            strength=strength,
            available=True,
            summary=" | ".join(parts),
            details={
                "fear_greed": fng,
                "fear_greed_regime": fng_note,
                "headline_count": len(headlines),
                "bullish_hits": bull_cnt,
                "bearish_hits": bear_cnt,
                "top_headlines": [{"title": h[:110], "score": round(s, 2)} for h, s in scored_headlines[:4]],
            },
        )
