"""
BackgroundScanner — постійне фонове сканування топ-15 монет.

Логіка:
  1. Кожні SCAN_INTERVAL_SECONDS обходить усі монети з SCAN_COINS
     (послідовно, з пейсингом — див. market_analyzer.scan_for_alerts)
  2. Якщо знаходить монету з confidence >= CONFIDENCE_THRESHOLD —
     надсилає повідомлення в Telegram користувачу
  3. Антидублікат: одна й та сама монета+напрямок не сповіщається
     повторно протягом COOLDOWN_MINUTES, навіть якщо вона залишається
     в топі кілька циклів підряд (інакше спам кожні 5 хвилин про той
     самий сигнал)

Захист від rate-limit (CoinGecko free tier ~30 запитів/хв):
  • SCAN_INTERVAL_SECONDS = 300 (5 хвилин) між повними проходами
  • delay_between = 1.5с між монетами всередині одного проходу
  • 15 монет × 4 запити × 1 прохід/5хв = добре в межах лімітів
"""
import asyncio
import logging
import time
from analyzers.market_analyzer import MarketAnalyzer, SCAN_COINS
from config import (
    SCANNER_INTERVAL_SECONDS,
    SCANNER_CONFIDENCE_THRESHOLD,
    SCANNER_COOLDOWN_MINUTES,
)

logger = logging.getLogger(__name__)

# ─── Налаштування (з config.py, з фолбеками) ──────────────────────────────

SCAN_INTERVAL_SECONDS = SCANNER_INTERVAL_SECONDS
CONFIDENCE_THRESHOLD  = SCANNER_CONFIDENCE_THRESHOLD
COOLDOWN_MINUTES      = SCANNER_COOLDOWN_MINUTES
DELAY_BETWEEN_COINS   = 1.5  # секунди між запитами по монетах (rate-limit захист)


class BackgroundScanner:

    def __init__(self, bot, chat_id: str, analyzer: MarketAnalyzer = None):
        """
        bot       — telegram.Bot інстанс (для надсилання повідомлень)
        chat_id   — chat_id користувача, якому надсилати сигнали
        analyzer  — спільний MarketAnalyzer (щоб не плодити HTTP-сесії)
        """
        self.bot = bot
        self.chat_id = chat_id
        self.analyzer = analyzer or MarketAnalyzer()
        self._running = False
        self._task: asyncio.Task | None = None
        # Антидублікат: {coin_direction: timestamp_останнього_сповіщення}
        self._last_alert_time: dict[str, float] = {}
        self.last_scan_time: float | None = None
        self.last_scan_results_count = 0
        self.total_alerts_sent = 0

    def start(self):
        """Запускає фоновий цикл сканування як asyncio.Task"""
        if self._running:
            logger.warning("Scanner already running")
            return
        self._running = True
        self._task = asyncio.create_task(self._run_loop())
        logger.info(f"✅ Background scanner started (interval={SCAN_INTERVAL_SECONDS}s, threshold={CONFIDENCE_THRESHOLD}%)")

    def stop(self):
        """Зупиняє фоновий цикл"""
        self._running = False
        if self._task:
            self._task.cancel()
        logger.info("🛑 Background scanner stopped")

    @property
    def is_running(self) -> bool:
        return self._running

    async def _run_loop(self):
        """Головний нескінченний цикл сканера"""
        # Невелика пауза перед першим запуском, щоб бот встиг повністю стартувати
        await asyncio.sleep(10)

        while self._running:
            try:
                await self._scan_once()
            except asyncio.CancelledError:
                logger.info("Scanner loop cancelled")
                break
            except Exception as e:
                logger.error(f"Scanner cycle error: {e}", exc_info=True)

            # Чекаємо до наступного циклу (навіть якщо була помилка —
            # не хочемо спінити CPU/мережу при постійних збоях)
            try:
                await asyncio.sleep(SCAN_INTERVAL_SECONDS)
            except asyncio.CancelledError:
                break

    async def _scan_once(self):
        """Один прохід сканування всіх монет"""
        logger.info(f"🔍 Background scan starting ({len(SCAN_COINS)} coins)...")
        start = time.time()

        alerts = await self.analyzer.scan_for_alerts(
            SCAN_COINS,
            confidence_threshold=CONFIDENCE_THRESHOLD,
            delay_between=DELAY_BETWEEN_COINS,
        )

        elapsed = time.time() - start
        self.last_scan_time = time.time()
        self.last_scan_results_count = len(alerts)
        logger.info(f"✅ Scan complete in {elapsed:.0f}s — {len(alerts)} alerts above threshold")

        for alert in alerts:
            await self._maybe_send_alert(alert)

    async def _maybe_send_alert(self, alert: dict):
        """
        Надсилає сповіщення якщо:
          1. Цей coin+direction ще не сповіщався, АБО
          2. Минуло більше COOLDOWN_MINUTES з останнього сповіщення
             про цю саму пару (coin, direction)
        """
        coin = alert["coin"]
        direction = alert["direction"]
        key = f"{coin}_{direction}"

        now = time.time()
        last_sent = self._last_alert_time.get(key)

        if last_sent and (now - last_sent) < COOLDOWN_MINUTES * 60:
            remaining = COOLDOWN_MINUTES - (now - last_sent) / 60
            logger.info(f"⏸️ Skip {key}: cooldown {remaining:.0f}min left")
            return

        # Позначаємо ВІДРАЗУ (до відправки), щоб при помилці відправки
        # не намагатись слати знову одразу в наступному циклі
        self._last_alert_time[key] = now

        try:
            message = self._format_alert_message(alert)
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=message,
                parse_mode='Markdown'
            )
            self.total_alerts_sent += 1
            logger.info(f"📤 Alert sent: {coin} {direction} ({alert['confidence']}%)")
        except Exception as e:
            logger.error(f"Failed to send alert for {coin}: {e}")

    @staticmethod
    def _format_alert_message(alert: dict) -> str:
        """Формує текст сповіщення про знайдений сигнал"""
        coin       = alert["coin"]
        direction  = alert["direction"]
        confidence = alert["confidence"]
        price      = alert["price"]
        change     = alert["change_24h"]
        rsi        = alert["rsi"]
        trend      = alert["trend"]
        score      = alert["score"]
        bull       = alert.get("bull", 0)
        bear       = alert.get("bear", 0)
        funding    = alert.get("funding_rate")
        reasons    = alert.get("reasons", [])

        sig_emoji = "🟢" if direction == "LONG" else "🔴"
        change_sign = "+" if change > 0 else ""

        reasons_str = "\n".join(f"• {r}" for r in reasons[:4])

        funding_line = ""
        if funding is not None:
            funding_line = f"💸 Funding: `{funding * 100:+.3f}%`\n"

        # Динамічна точність ціни: дрібні монети потребують більше знаків,
        # великі (BTC) виглядають зайво з 6 нулями після крапки
        price_decimals = 2 if price >= 1 else (4 if price >= 0.01 else 6)
        price_str = f"${price:,.{price_decimals}f}"

        return (
            f"🚨 *АВТО-СИГНАЛ ВИЯВЛЕНО*\n"
            f"━━━━━━━━━━━━━━━━━━━\n\n"
            f"{sig_emoji} *{coin}/USDT* → *{direction}*\n"
            f"📊 Впевненість: *{confidence}%*\n"
            f"🎯 Скоринг: `{score:+.1f}/10`\n\n"
            f"💰 Ціна: `{price_str}` ({change_sign}{change:.2f}%)\n"
            f"📈 RSI: `{rsi:.0f}`  |  Тренд: {trend}\n"
            f"{funding_line}"
            f"🟢 Бичачих: {bull}  |  🔴 Ведмежих: {bear}\n\n"
            f"*Причини:*\n{reasons_str}\n\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"👉 Напиши *{coin}* в чат для повного AI-аналізу\n"
            f"⚠️ _Не є фінансовою порадою_"
        )
