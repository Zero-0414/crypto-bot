"""
Fear & Greed Index + Crypto News — повністю безкоштовно, без API ключів.

Джерела новин:
  1. cryptocurrency.cv  — JSON REST API, без ключа, 200+ джерел
  2. CoinTelegraph RSS  — офіційний RSS-фід
  3. CoinDesk RSS       — офіційний RSS-фід
"""
import aiohttp
import asyncio
import logging
import xml.etree.ElementTree as ET
from config import FEAR_GREED_URL

logger = logging.getLogger(__name__)

# ─── Безкоштовні новинні ендпоінти ────────────────────────────────────────────
CRYPTOCV_API    = "https://cryptocurrency.cv/api/v1/news"   # JSON, без ключа
COINTELEGRAPH_RSS = "https://cointelegraph.com/rss"
COINDESK_RSS      = "https://feeds.feedburner.com/CoinDesk"
DECRYPT_RSS       = "https://decrypt.co/feed"
# ──────────────────────────────────────────────────────────────────────────────

HEADERS = {"User-Agent": "Mozilla/5.0 CryptoBotResearch/1.0"}


class SentimentFetcher:
    """Fetches Fear & Greed Index + crypto news без жодних API ключів"""

    def __init__(self):
        self.session = None

    async def get_session(self) -> aiohttp.ClientSession:
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=12),
                headers=HEADERS
            )
        return self.session

    # ──────────── Fear & Greed ────────────────────────────────────────────────

    async def get_fear_greed_index(self) -> dict:
        """alternative.me — безкоштовний, без ключа"""
        session = await self.get_session()
        try:
            async with session.get(FEAR_GREED_URL, params={"limit": 1}) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if data.get("data"):
                        d = data["data"][0]
                        value = int(d.get("value", 50))
                        label = d.get("value_classification", "Neutral")
                        label_ua = {
                            "Extreme Fear": "Екстремальний страх",
                            "Fear": "Страх",
                            "Neutral": "Нейтрально",
                            "Greed": "Жадібність",
                            "Extreme Greed": "Екстремальна жадібність",
                        }
                        return {"value": value, "label": label_ua.get(label, label)}
        except Exception as e:
            logger.warning(f"Fear & Greed error: {e}")
        return {"value": 50, "label": "Нейтрально"}

    # ──────────── cryptocurrency.cv JSON API ─────────────────────────────────

    async def _fetch_cryptocv(self, coin: str) -> list:
        """
        cryptocurrency.cv — real-time JSON API без ключа.
        Фільтруємо за тікером монети.
        """
        session = await self.get_session()
        results = []
        try:
            params = {"q": coin, "limit": 10}
            async with session.get(CRYPTOCV_API, params=params) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    items = data if isinstance(data, list) else data.get("data", data.get("articles", []))
                    for item in items[:5]:
                        title = (
                            item.get("title")
                            or item.get("headline")
                            or item.get("name", "")
                        ).strip()
                        url   = item.get("url") or item.get("link", "")
                        if title:
                            results.append({
                                "title": title,
                                "url": url,
                                "sentiment": self._guess_sentiment(title),
                                "source": "cryptocurrency.cv",
                            })
        except Exception as e:
            logger.warning(f"cryptocurrency.cv error: {e}")
        return results

    # ──────────── RSS-парсер (CoinTelegraph / CoinDesk / Decrypt) ────────────

    async def _fetch_rss(self, url: str, coin: str, source_name: str) -> list:
        """Парсимо RSS-стрічку і фільтруємо статті де згадується монета"""
        session = await self.get_session()
        results = []
        try:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return []
                raw = await resp.text()

            root = ET.fromstring(raw)
            ns = {"atom": "http://www.w3.org/2005/Atom"}

            # Підтримка і RSS 2.0, і Atom
            items = root.findall(".//item") or root.findall(".//atom:entry", ns)

            coin_lower = coin.lower()
            coin_names = {
                "BTC": ["bitcoin", "btc"],
                "ETH": ["ethereum", "eth", "ether"],
                "SOL": ["solana", "sol"],
                "ADA": ["cardano", "ada"],
                "XRP": ["ripple", "xrp"],
                "BNB": ["binance", "bnb"],
                "DOGE": ["dogecoin", "doge"],
                "AVAX": ["avalanche", "avax"],
                "DOT": ["polkadot", "dot"],
                "MATIC": ["polygon", "matic"],
                "LINK": ["chainlink", "link"],
                "UNI": ["uniswap", "uni"],
                "LTC": ["litecoin", "ltc"],
            }
            keywords = coin_names.get(coin.upper(), [coin_lower, coin.upper()])

            for item in items:
                # Витягуємо заголовок і посилання незалежно від формату
                title_el = item.find("title") or item.find("atom:title", ns)
                link_el  = (
                    item.find("link")
                    or item.find("atom:link", ns)
                    or item.find("guid")
                )
                if title_el is None:
                    continue

                title = (title_el.text or "").strip()
                link  = ""
                if link_el is not None:
                    link = link_el.get("href") or link_el.text or ""

                # Фільтр: стаття має стосуватись нашої монети
                title_lower = title.lower()
                if any(kw in title_lower for kw in keywords):
                    results.append({
                        "title": title,
                        "url": link.strip(),
                        "sentiment": self._guess_sentiment(title),
                        "source": source_name,
                    })

                if len(results) >= 3:
                    break

        except Exception as e:
            logger.warning(f"RSS {source_name} error: {e}")
        return results

    # ──────────── Визначення тональності за ключовими словами ─────────────────

    @staticmethod
    def _guess_sentiment(text: str) -> str:
        text_l = text.lower()
        positive_words = [
            "surge", "rally", "bull", "gain", "rise", "soar", "high",
            "pump", "ath", "record", "breakout", "купівля", "зростання",
            "рекорд", "прорив", "відновлення", "moon", "up", "profit",
            "adoption", "launch", "partnership"
        ]
        negative_words = [
            "crash", "drop", "fall", "bear", "loss", "decline", "dump",
            "low", "sell-off", "liquidation", "hack", "exploit", "ban",
            "падіння", "крах", "обвал", "заборона", "ризик", "небезпека",
            "down", "plunge", "regulation", "fear", "warning"
        ]
        pos = sum(1 for w in positive_words if w in text_l)
        neg = sum(1 for w in negative_words if w in text_l)
        if pos > neg:
            return "positive"
        if neg > pos:
            return "negative"
        return "neutral"

    # ──────────── Open Interest (Binance Futures, без ключа) ─────────────────

    async def get_open_interest(self, symbol: str) -> dict:
        try:
            session = await self.get_session()
            url = "https://fapi.binance.com/fapi/v1/openInterest"
            async with session.get(url, params={"symbol": f"{symbol}USDT"}) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return {"open_interest": float(data.get("openInterest", 0)), "available": True}
        except Exception:
            pass
        return {"open_interest": 0, "available": False}

    # ──────────── Головний метод ──────────────────────────────────────────────

    async def fetch_all(self, symbol: str) -> dict:
        """Збирає всі дані паралельно"""
        fg_task  = self.get_fear_greed_index()
        cv_task  = self._fetch_cryptocv(symbol)
        ct_task  = self._fetch_rss(COINTELEGRAPH_RSS, symbol, "CoinTelegraph")
        cd_task  = self._fetch_rss(COINDESK_RSS,      symbol, "CoinDesk")
        dc_task  = self._fetch_rss(DECRYPT_RSS,        symbol, "Decrypt")
        oi_task  = self.get_open_interest(symbol)

        fear_greed, cv_news, ct_news, cd_news, dc_news, oi = await asyncio.gather(
            fg_task, cv_task, ct_task, cd_task, dc_task, oi_task
        )

        # Обʼєднуємо новини, видаляємо дублікати за заголовком
        all_news = []
        seen_titles = set()
        for article in (cv_news + ct_news + cd_news + dc_news):
            t = article["title"][:60]
            if t not in seen_titles:
                seen_titles.add(t)
                all_news.append(article)
            if len(all_news) >= 4:
                break

        # Якщо нічого не знайдено — загальні крипто новини
        if not all_news:
            all_news = [{
                "title": f"Новини по {symbol} не знайдено — перевір великі крипто видання",
                "url": f"https://cointelegraph.com/tags/{symbol.lower()}",
                "sentiment": "neutral",
                "source": "CoinTelegraph",
            }]

        return {
            "fear_greed": fear_greed,
            "news": all_news,
            "open_interest": oi,
        }
