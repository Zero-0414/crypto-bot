"""
MarketAnalyzer — головний оркестратор.

Нове:
  • exchange_count — скільки бірж повернули дані (відображається у звіті)
  • quick_scan(coins) — сканує список монет і повертає найкращий сигнал
"""
import asyncio
import logging
from analyzers.exchange_fetcher import ExchangeDataFetcher
from analyzers.indicators import TechnicalIndicators
from analyzers.sentiment import SentimentFetcher
from analyzers.ai_analyzer import AIAnalyzer

logger = logging.getLogger(__name__)

# Монети для авто-сканування найкращого сигналу
SCAN_COINS = [
    "BTC", "ETH", "SOL", "BNB", "XRP",
    "ADA", "AVAX", "DOT", "LINK", "MATIC",
    "DOGE", "LTC", "UNI", "ATOM", "FIL"
]


class MarketAnalyzer:

    def __init__(self):
        self.exchange  = ExchangeDataFetcher()
        self.indicators = TechnicalIndicators()
        self.sentiment = SentimentFetcher()
        self.ai        = AIAnalyzer()

    async def analyze(self, coin: str) -> dict:
        """Повний аналіз однієї монети"""
        coin = coin.upper().strip()

        # 1. Ринкові дані (включно з funding rate / open interest)
        market = await self.exchange.get_aggregated_market_data(coin)
        if market.get("error"):
            return {"error": market["error"]}

        # 2. Індикатори
        klines      = market.get("klines", [])
        price       = market.get("price", 0)
        change      = market.get("price_change_24h", 0)
        derivatives = market.get("derivatives", {})
        ind         = self.indicators.calculate_all(klines, price, change, derivatives)
        sr          = ind.get("support_resistance", {})

        # 3. Сентимент (паралельно)
        sentiment = await self.sentiment.fetch_all(coin)

        # 4. Контекст для AI
        full = {
            "coin":            coin,
            "price":           price,
            "price_change_24h": change,
            "volume_24h":      market.get("volume_24h", 0),
            "high_24h":        market.get("high_24h", price),
            "low_24h":         market.get("low_24h", price),
            "indicators":      ind,
            "fear_greed":      sentiment.get("fear_greed", {}),
            "news":            sentiment.get("news", []),
            "exchanges":       market.get("exchanges", {}),
        }

        # 5. AI прогноз
        ai = await self.ai.analyze(full)

        # 6. Джерело даних
        ex = market.get("exchanges", {})
        exchange_count = market.get("exchange_count", 1)

        return {
            "coin":            coin,
            "price":           price,
            "price_change_24h": change,
            "volume_24h":      market.get("volume_24h", 0),
            "high_24h":        market.get("high_24h", price),
            "low_24h":         market.get("low_24h", price),
            "exchanges":       ex,
            "exchange_count":  exchange_count,
            "data_source":     market.get("data_source", "CoinGecko"),
            "indicators": {
                "rsi":          ind.get("rsi", 50),
                "stoch_rsi":    ind.get("stoch_rsi", {}),
                "macd_signal":  ind.get("macd_signal", "N/A"),
                "macd":         ind.get("macd", {}),
                "bollinger":    ind.get("bollinger", {}),
                "bb_position":  ind.get("bb_position", "N/A"),
                "atr":          ind.get("atr", 0),
                "obv":          ind.get("obv", {}),
                "volume":       ind.get("volume", {}),
                "trend":        ind.get("trend", {}),
                "signal_score": ind.get("signal_score", {}),
                "derivatives":  derivatives,
            },
            "support_resistance": {
                "supports":    sr.get("supports", []),
                "resistances": sr.get("resistances", []),
                "pivot":       sr.get("pivot", price),
            },
            "fear_greed": sentiment.get("fear_greed", {}),
            "news":        sentiment.get("news", []),
            "signal": {
                "direction":            ai.get("direction", "NEUTRAL"),
                "confidence":           ai.get("confidence", 50),
                "predictability_score": ai.get("predictability_score", 5),
                "stop_loss":            ai.get("stop_loss", price * 0.98),
                "take_profit_1":        ai.get("take_profit_1", price * 1.03),
                "take_profit_2":        ai.get("take_profit_2", price * 1.06),
                "key_factor":           ai.get("key_factor", ""),
            },
            "ai_forecast": {
                "summary":     ai.get("summary", ""),
                "upside_pct":  ai.get("upside_pct", 3.0),
                "downside_pct": ai.get("downside_pct", 4.0),
            },
        }

    async def _quick_analyze(self, coin: str) -> dict | None:
        """
        Швидкий аналіз без AI — тільки технічний скоринг + funding/OI.
        Використовується для сканування всіх монет.
        """
        try:
            market = await self.exchange.get_aggregated_market_data(coin)
            if market.get("error") or not market.get("price"):
                return None
            klines      = market.get("klines", [])
            price       = market.get("price", 0)
            change      = market.get("price_change_24h", 0)
            derivatives = market.get("derivatives", {})
            if len(klines) < 30:
                return None
            ind = self.indicators.calculate_all(klines, price, change, derivatives)
            scoring = ind.get("signal_score", {})
            exchange_count = market.get("exchange_count", 1)
            return {
                "coin":           coin,
                "price":          price,
                "change_24h":     change,
                "score":          scoring.get("score", 0),
                "direction":      scoring.get("direction", "NEUTRAL"),
                "confidence":     scoring.get("confidence", 30),
                "predictability": abs(scoring.get("score", 0)),
                "bull":           scoring.get("bullish_signals", 0),
                "bear":           scoring.get("bearish_signals", 0),
                "reasons":        scoring.get("reasons", []),
                "rsi":            ind.get("rsi", 50),
                "trend":          ind.get("trend", {}).get("label", "N/A"),
                "atr":            ind.get("atr", 0),
                "exchange_count": exchange_count,
                "volume":         market.get("volume_24h", 0),
                "funding_rate":   derivatives.get("funding_rate"),
            }
        except Exception as e:
            logger.warning(f"Quick scan error for {coin}: {e}")
            return None

    async def _scan_coins_throttled(self, coins: list, delay_between: float = 1.3) -> list:
        """
        Обходить список монет ПОСЛІДОВНО з паузою між запитами.

        Чому не asyncio.gather: CoinGecko free tier має ліміт ~30 запитів/хв.
        Кожна монета робить 4 запити (ticker, ohlc, market_chart, derivatives),
        тож паралельний gather по 15 монетах = 60 запитів одночасно → 429 rate limit.

        delay_between=1.3s × 15 монет ≈ 20 сек на повний прохід — безпечно
        вкладається в ліміт навіть з запасом на інші виклики бота.
        """
        results = []
        for coin in coins:
            try:
                r = await self._quick_analyze(coin)
                if r:
                    results.append(r)
            except Exception as e:
                logger.warning(f"Throttled scan error for {coin}: {e}")
            await asyncio.sleep(delay_between)
        return results

    async def find_best_signal(self, progress_callback=None) -> dict:
        """
        Сканує SCAN_COINS (з пейсингом проти rate-limit) і повертає монету
        з найкращим (найбільш передбачуваним) сигналом. Викликається вручну
        кнопкою "🔥 Найкращий сигнал".
        """
        if progress_callback:
            await progress_callback(f"🔍 Сканую {len(SCAN_COINS)} монет...\n⏳ ~20-25 секунд (з захистом від rate-limit)")

        valid = await self._scan_coins_throttled(SCAN_COINS, delay_between=1.3)

        if not valid:
            return {"error": "Не вдалось отримати дані для жодної монети"}

        directional = [r for r in valid if r["direction"] != "NEUTRAL" and r["confidence"] >= 55]
        if not directional:
            directional = [r for r in valid if r["direction"] != "NEUTRAL"]
        if not directional:
            directional = valid

        directional.sort(key=lambda x: abs(x["score"]) * x["confidence"], reverse=True)
        best = directional[0]

        if progress_callback:
            await progress_callback(f"🎯 Знайшов найкращий сигнал: *{best['coin']}*\n⏳ Запускаю повний AI-аналіз...")

        full_result = await self.analyze(best["coin"])

        full_result["scan_info"] = {
            "scanned": len(SCAN_COINS),
            "valid":   len(valid),
            "top3": [
                {"coin": r["coin"], "direction": r["direction"],
                 "confidence": r["confidence"], "score": r["score"]}
                for r in directional[:3]
            ]
        }
        return full_result

    async def scan_for_alerts(self, coins: list, confidence_threshold: int = 70,
                               delay_between: float = 1.5) -> list:
        """
        Призначено для фонового сканера (background_scanner.py).

        Відмінність від find_best_signal: не шукає ОДНУ найкращу монету —
        повертає ВСІ монети що перевищили порог впевненості, бо користувач
        хоче отримувати всі знахідки з високою вірогідністю, а не тільки топ-1.

        delay_between трохи більший (1.5s) ніж у find_best_signal, бо цей
        метод викликається періодично у фоні, де немає користувача що чекає
        результат — можна дозволити собі бути обережнішим з лімітами.
        """
        valid = await self._scan_coins_throttled(coins, delay_between=delay_between)

        alerts = [
            r for r in valid
            if r["direction"] != "NEUTRAL" and r["confidence"] >= confidence_threshold
        ]
        alerts.sort(key=lambda x: abs(x["score"]) * x["confidence"], reverse=True)
        return alerts
