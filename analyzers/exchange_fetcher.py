"""
ExchangeDataFetcher — переписано на CoinGecko Public API.

Причина: PythonAnywhere безкоштовний план блокує api.binance.com,
api.bybit.com і api.okx.com. CoinGecko (api.coingecko.com) не заблокований
і агрегує дані з усіх бірж сам.

Ендпоінти (всі безкоштовні, без ключа):
  /simple/price            — поточна ціна, зміна 24г, обʼєм
  /coins/{id}/ohlc         — свічки OHLC (авто-гранулярність)
  /coins/{id}/market_chart — ціна + обʼєм по часу (для кращих свічок)
  /coins/markets           — bulk ринкові дані (для scan)

Маппінг тікерів: BTC → bitcoin, ADA → cardano, тощо.
"""

import aiohttp
import asyncio
import logging
import time
from typing import Optional
from config import COINGECKO_API_KEY

logger = logging.getLogger(__name__)

BASE = "https://api.coingecko.com/api/v3"

HEADERS = {
    "User-Agent": "CryptoFuturesBot/2.0",
    "Accept": "application/json",
}
if COINGECKO_API_KEY:
    # Demo-ключ передається через header x-cg-demo-api-key
    HEADERS["x-cg-demo-api-key"] = COINGECKO_API_KEY

# Без ключа CoinGecko keyless API дає лише 5-15 запитів/хв — для безпеки
# ставимо обережний інтервал між запитами. З ключем (100/хв) можна швидше.
MIN_REQUEST_INTERVAL = 0.7 if COINGECKO_API_KEY else 4.5

# Тікер → CoinGecko ID
COIN_ID_MAP = {
    "BTC":   "bitcoin",
    "ETH":   "ethereum",
    "SOL":   "solana",
    "BNB":   "binancecoin",
    "XRP":   "ripple",
    "ADA":   "cardano",
    "AVAX":  "avalanche-2",
    "DOT":   "polkadot",
    "MATIC": "matic-network",
    "DOGE":  "dogecoin",
    "LTC":   "litecoin",
    "LINK":  "chainlink",
    "UNI":   "uniswap",
    "ATOM":  "cosmos",
    "FIL":   "filecoin",
    "TIA":   "celestia",
    "ARB":   "arbitrum",
    "OP":    "optimism",
    "INJ":   "injective-protocol",
    "SUI":   "sui",
    "APT":   "aptos",
    "NEAR":  "near",
    "FTM":   "fantom",
    "SAND":  "the-sandbox",
    "MANA":  "decentraland",
    "AAVE":  "aave",
    "MKR":   "maker",
    "COMP":  "compound-governance-token",
    "CRV":   "curve-dao-token",
    "GRT":   "the-graph",
    "ALGO":  "algorand",
    "VET":   "vechain",
    "XLM":   "stellar",
    "ICP":   "internet-computer",
    "HBAR":  "hedera-hashgraph",
    "ETC":   "ethereum-classic",
    "XMR":   "monero",
    "BCH":   "bitcoin-cash",
    "TON":   "the-open-network",
    "SHIB":  "shiba-inu",
    "PEPE":  "pepe",
    "WIF":   "dogwifcoin",
    "BONK":  "bonk",
}


def get_coin_id(symbol: str) -> Optional[str]:
    """Конвертує тікер у CoinGecko ID"""
    return COIN_ID_MAP.get(symbol.upper())


class ExchangeDataFetcher:

    def __init__(self):
        self.session: Optional[aiohttp.ClientSession] = None
        self._deriv_cache: list = []
        self._deriv_cache_time: float = 0
        self._oi_history: dict = {}  # symbol -> last seen open_interest
        self._last_request_time: float = 0.0
        self._rate_lock = asyncio.Lock()

    async def get_session(self) -> aiohttp.ClientSession:
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=20),
                headers=HEADERS
            )
        return self.session

    async def close(self):
        if self.session and not self.session.closed:
            await self.session.close()

    async def _throttle(self):
        """
        Глобальний rate-limiter — гарантує мінімальний інтервал між
        будь-якими запитами до CoinGecko з цього інстансу, незалежно від
        того, скільки задач викликають запити паралельно (asyncio.gather).

        Без ключа: 4.5с між запитами ≈ 13 запитів/хв (в межах 5-15/хв ліміту).
        З ключем: 0.7с між запитами ≈ 85 запитів/хв (в межах 100/хв ліміту).
        """
        async with self._rate_lock:
            now = time.monotonic()
            elapsed = now - self._last_request_time
            if elapsed < MIN_REQUEST_INTERVAL:
                await asyncio.sleep(MIN_REQUEST_INTERVAL - elapsed)
            self._last_request_time = time.monotonic()

    async def _get_json(self, url: str, params: dict = None, retries: int = 2) -> tuple:
        """
        Єдина точка для всіх GET-запитів до CoinGecko.
        Повертає (status_code, data_or_none).

        На 429 (rate limit) робить експоненційний backoff і повторює,
        замість того щоб просто здаватись — саме це найімовірніша причина
        чому бот "не завжди знаходить монети": один випадковий 429 раніше
        призводив до миттєвого fail, тепер чекаємо і пробуємо ще раз.
        """
        session = await self.get_session()
        last_status = None
        for attempt in range(retries + 1):
            await self._throttle()
            try:
                async with session.get(url, params=params) as resp:
                    last_status = resp.status
                    if resp.status == 200:
                        data = await resp.json()
                        return 200, data
                    elif resp.status == 429:
                        wait = 8 * (attempt + 1)  # 8с, 16с, 24с
                        logger.warning(f"429 rate limit на {url} — чекаю {wait}с (спроба {attempt+1}/{retries+1})")
                        if attempt < retries:
                            await asyncio.sleep(wait)
                            continue
                    else:
                        body = await resp.text()
                        logger.warning(f"CoinGecko {resp.status} на {url}: {body[:200]}")
                        return resp.status, None
            except asyncio.TimeoutError:
                logger.warning(f"Timeout на {url} (спроба {attempt+1})")
            except Exception as e:
                logger.warning(f"Помилка запиту {url}: {e}")
        return last_status or 0, None

    # ─── Поточна ціна + тікер ────────────────────────────────────────────────

    async def _get_ticker(self, coin_id: str) -> dict:
        """
        /coins/markets — ціна, зміна 24г, обʼєм, high/low
        Повертає дані з CoinGecko (агрегат з усіх бірж).
        """
        url = f"{BASE}/coins/markets"
        params = {
            "vs_currency": "usd",
            "ids": coin_id,
            "price_change_percentage": "24h",
        }
        status, data = await self._get_json(url, params)
        if status == 200 and data:
            d = data[0]
            return {
                "price":           float(d.get("current_price") or 0),
                "price_change_24h": float(d.get("price_change_percentage_24h") or 0),
                "volume_24h":      float(d.get("total_volume") or 0),
                "high_24h":        float(d.get("high_24h") or 0),
                "low_24h":         float(d.get("low_24h") or 0),
                "market_cap":      float(d.get("market_cap") or 0),
            }
        return {}

    # ─── Свічки OHLC ─────────────────────────────────────────────────────────

    async def _get_ohlc(self, coin_id: str) -> list:
        """
        /coins/{id}/ohlc — CoinGecko більше не приймає довільне число днів,
        тільки фіксований набір: 1, 7, 14, 30, 90, 180, 365.

        Гранулярність авто-визначається по days:
          days=1..2   → 30-хвилинні свічки
          days=3..30  → 4-годинні свічки
          days=31+    → 4-денні свічки

        Беремо days=30 → 4-годинні свічки, ~180 штук за місяць.
        Нашим індикаторам (EMA50, EMA200, MACD 26/12/9) потрібно
        щонайменше 35-50 точок, а для надійного EMA200 — якомога більше
        історії в межах доступної гранулярності.
        """
        url = f"{BASE}/coins/{coin_id}/ohlc"
        params = {"vs_currency": "usd", "days": "30"}
        status, raw = await self._get_json(url, params)
        if status != 200 or not raw:
            return []
        candles = []
        for row in raw:
            if len(row) >= 5:
                candles.append({
                    "timestamp": row[0],
                    "open":  float(row[1]),
                    "high":  float(row[2]),
                    "low":   float(row[3]),
                    "close": float(row[4]),
                    "volume": 0.0,  # заповнимо з market_chart нижче
                })
        return candles

    async def _get_volume_series(self, coin_id: str) -> dict:
        """
        /coins/{id}/market_chart?days=30 → часовий ряд [timestamp, volume].
        Той самий період що й OHLC (days=30), щоб бакети співпадали.
        Бакет округлюємо до 4 годин — гранулярність свічок при days=30.
        """
        url = f"{BASE}/coins/{coin_id}/market_chart"
        params = {"vs_currency": "usd", "days": "30"}
        status, data = await self._get_json(url, params)
        vol_map = {}
        if status == 200 and data:
            bucket_ms = 4 * 3_600_000  # 4 години в мс
            for ts, vol in data.get("total_volumes", []):
                bucket = (ts // bucket_ms) * bucket_ms
                vol_map[bucket] = float(vol)
        return vol_map

    # ─── Funding Rate + Open Interest ────────────────────────────────────────

    async def _get_derivatives_list(self) -> list:
        """
        /derivatives — повний список перпетуал-контрактів з усіх бірж.
        Кешуємо на 5 хвилин (це великий запит ~5000+ рядків).
        """
        now = time.monotonic()
        if self._deriv_cache and (now - self._deriv_cache_time) < 300:
            return self._deriv_cache

        url = f"{BASE}/derivatives"
        status, data = await self._get_json(url)
        if status == 200 and data:
            self._deriv_cache = data
            self._deriv_cache_time = now
            return data
        return self._deriv_cache or []

    async def get_derivatives_data(self, symbol: str) -> dict:
        """
        Знаходить funding_rate + open_interest для символу серед топових
        перпетуалів (USDT-margined, найбільший OI = найрепрезентативніший).

        oi_trend визначаємо порівнюючи поточний OI з попереднім знятим
        значенням (зберігається у пам'яті між скан-циклами).
        """
        all_deriv = await self._get_derivatives_list()
        if not all_deriv:
            return {}

        # Шукаємо USDT-перпетуали для цього символу, беремо найбільший OI
        candidates = [
            d for d in all_deriv
            if d.get("symbol", "").upper().startswith(symbol.upper())
            and d.get("contract_type") == "perpetual"
            and "USDT" in d.get("symbol", "").upper()
            and d.get("open_interest")
        ]
        if not candidates:
            # Fallback: будь-який перпетуал з цим index_id
            candidates = [
                d for d in all_deriv
                if d.get("index_id", "").upper() == symbol.upper()
                and d.get("open_interest")
            ]
        if not candidates:
            return {}

        best = max(candidates, key=lambda d: d.get("open_interest") or 0)
        funding_rate = best.get("funding_rate")
        open_interest = best.get("open_interest")

        # OI trend: порівнюємо з попереднім зафіксованим значенням
        oi_trend = "flat"
        prev_oi = self._oi_history.get(symbol)
        if prev_oi and open_interest:
            change_pct = (open_interest - prev_oi) / prev_oi * 100
            if change_pct > 2:
                oi_trend = "rising"
            elif change_pct < -2:
                oi_trend = "falling"
        if open_interest:
            self._oi_history[symbol] = open_interest

        return {
            "funding_rate": funding_rate,
            "open_interest": open_interest,
            "oi_trend": oi_trend,
            "market": best.get("market", ""),
        }

    # ─── Головний метод ───────────────────────────────────────────────────────

    async def get_aggregated_market_data(self, symbol: str) -> dict:
        """
        Головний метод. Запити йдуть ПОСЛІДОВНО, бо з rate-limiter
        паралельний asyncio.gather однаково чекає в черзі, але без lock
        може відправити кілька запитів разом і отримати 429.

        З ключем: ~3-4 сек. Без ключа: ~18 сек.
        """
        coin_id = get_coin_id(symbol)
        if not coin_id:
            coin_id = await self._search_coin_id(symbol)
            if not coin_id:
                return {"error": f"Монету '{symbol}' не знайдено. Спробуй: BTC, ETH, SOL, ADA, XRP"}

        ticker = await self._get_ticker(coin_id)
        if not ticker or ticker.get("price", 0) == 0:
            return {"error": f"Немає даних ціни для {symbol}. CoinGecko може бути недоступний, спробуй пізніше."}

        candles   = await self._get_ohlc(coin_id)
        vol_map   = await self._get_volume_series(coin_id)
        derivatives = await self.get_derivatives_data(symbol)

        # Додаємо обʼєм до свічок (бакет 4 години — гранулярність при days=7)
        daily_vol = ticker.get("volume_24h", 0)
        bucket_ms = 4 * 3_600_000
        n_candles = max(len(candles), 1)
        for c in candles:
            bucket = (c["timestamp"] // bucket_ms) * bucket_ms
            c["volume"] = (
                vol_map.get(bucket) or
                vol_map.get(bucket - bucket_ms) or
                vol_map.get(bucket + bucket_ms) or
                (daily_vol * 4 / 24)  # fallback: 4-годинна частка добового обʼєму
            )

        price = ticker["price"]
        api_status = "з ключем (100/хв)" if COINGECKO_API_KEY else "без ключа (5-15/хв)"

        return {
            "symbol":           symbol,
            "price":            price,
            "price_change_24h": ticker.get("price_change_24h", 0),
            "volume_24h":       daily_vol,
            "high_24h":         ticker.get("high_24h", price * 1.02),
            "low_24h":          ticker.get("low_24h",  price * 0.98),
            "klines":           candles,
            "derivatives":      derivatives,
            "exchanges":        {"coingecko": price},
            "exchange_count":   1,
            "data_source":      f"CoinGecko {api_status}",
            "candle_count":     len(candles),
        }

    async def _search_coin_id(self, symbol: str) -> Optional[str]:
        """
        Пошук coin_id якщо тікер не в статичному COIN_ID_MAP.
        Шукаємо точний збіг по символу і беремо монету з найменшим
        market_cap_rank (= найвідоміша), щоб не брати дрібні токени
        з тим самим тікером.
        """
        url = f"{BASE}/search"
        status, data = await self._get_json(url, {"query": symbol})
        if status == 200 and data:
            coins = data.get("coins", [])
            matches = [
                c for c in coins
                if c.get("symbol", "").upper() == symbol.upper()
            ]
            if matches:
                # Беремо з найменшим market_cap_rank (None → великий rank)
                best = min(matches, key=lambda c: c.get("market_cap_rank") or 99999)
                logger.info(f"Знайдено через пошук: {symbol} → {best['id']} (rank #{best.get('market_cap_rank')})")
                return best["id"]
        logger.warning(f"Монету {symbol} не знайдено в CoinGecko search")
        return None
