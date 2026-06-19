"""
Crypto Futures Analysis Telegram Bot — покращена версія.

Нові функції:
  • Кнопка "🔥 Найкращий сигнал" — сканує 15 монет і знаходить найточніший
  • exchange_count — показує скільки бірж дали дані
  • Signal Score + Predictability у звіті
  • Stochastic RSI, ATR, OBV, Funding Rate, Open Interest у деталях
  • Top-3 з результатів сканування
  • 🆕 Фоновий сканер — постійно моніторить 15 монет і сам надсилає
    повідомлення при знаходженні сигналу з високою впевненістю
"""
import asyncio
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)
from config import TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, SCANNER_ENABLED
from analyzers.market_analyzer import MarketAnalyzer
from analyzers.background_scanner import BackgroundScanner

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

analyzer = MarketAnalyzer()

# Глобальний інстанс сканера — створюється у post_init після старту бота,
# бо потребує bot.send_message, доступний лише після Application.build()
scanner: BackgroundScanner | None = None

POPULAR_COINS = ["BTC", "ETH", "SOL", "ADA", "XRP", "BNB", "DOGE", "AVAX", "DOT", "MATIC"]

# ─── /start ──────────────────────────────────────────────────────────────────

def build_main_keyboard() -> InlineKeyboardMarkup:
    keyboard = []
    row = []
    for i, coin in enumerate(POPULAR_COINS):
        row.append(InlineKeyboardButton(f"🪙 {coin}", callback_data=f"analyze_{coin}"))
        if len(row) == 3 or i == len(POPULAR_COINS) - 1:
            keyboard.append(row)
            row = []
    keyboard.append([
        InlineKeyboardButton("🔥 Найкращий сигнал зараз", callback_data="best_signal")
    ])
    return InlineKeyboardMarkup(keyboard)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    logger.info(f"📍 /start from chat_id={chat_id} (потрібен для TELEGRAM_CHAT_ID у налаштуваннях)")

    reply_markup = build_main_keyboard()
    scanner_line = ""
    if scanner and scanner.is_running:
        scanner_line = "🟢 Фоновий сканер: *активний* (перевіряє ринок кожні 5 хв)\n\n"
    elif SCANNER_ENABLED and not TELEGRAM_CHAT_ID:
        scanner_line = (
            f"⚠️ Фоновий сканер вимкнено: TELEGRAM_CHAT_ID не задано.\n"
            f"Твій chat_id: `{chat_id}`\n"
            f"Додай його у налаштування хостингу як TELEGRAM_CHAT_ID і передеплой.\n\n"
        )

    text = (
        "🤖 *Crypto Futures Analyst Bot*\n\n"
        f"{scanner_line}"
        "📊 Дані: CoinGecko (агрегат 20+ бірж)\n\n"
        "Що вмію:\n"
        "• RSI, Stoch RSI, MACD, Bollinger, ATR, OBV\n"
        "• Funding Rate + Open Interest (ф'ючерси) 🆕\n"
        "• Індекс страху та жадібності\n"
        "• Рівні підтримки/опору\n"
        "• Новини з CoinTelegraph, CoinDesk, Decrypt\n"
        "• ШІ-прогноз на 6 годин\n"
        "• Сигнал Long/Short + SL/TP по ATR\n"
        "• 🔥 *Авто-пошук найкращого сигналу* серед 15 монет\n"
        "• 🆕 *Фоновий моніторинг 24/7* — сам сповіщає про сильні сигнали\n\n"
        "👇 Обери монету або напиши тікер (напр. `BTC`, `ADA`)\n\n"
        "ℹ️ /scanner — статус та керування фоновим сканером"
    )
    if update.message:
        await update.message.reply_text(text, parse_mode='Markdown', reply_markup=reply_markup)
    else:
        await update.callback_query.message.reply_text(text, parse_mode='Markdown', reply_markup=reply_markup)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📖 *Як користуватись:*\n\n"
        "1. /start → вибери монету з кнопок\n"
        "2. Або просто напиши тікер: `BTC`, `ETH`, `SOL`\n"
        "3. Натисни *🔥 Найкращий сигнал* — бот просканує 15 монет\n"
        "   і знайде ту, де рух найбільш передбачуваний прямо зараз\n"
        "4. /scanner — перевірити фоновий сканер (працює постійно,\n"
        "   сам надсилає сигнал якщо знайде щось сильне)\n\n"
        "📊 *Що означає Predictability Score:*\n"
        "1-3 = слабкий сигнал, багато шуму\n"
        "4-6 = помірний сигнал\n"
        "7-9 = чіткий сигнал, мало шуму\n"
        "10  = всі індикатори згодні ✅\n\n"
        "💸 *Funding Rate:*\n"
        "Негативний → шорти платять лонгам (можливий short squeeze, бичаче)\n"
        "Позитивний → лонги платять шортам (ринок перегрітий, ведмеже)\n\n"
        "⚠️ Не є фінансовою порадою. Торгуй на свій ризик!",
        parse_mode='Markdown'
    )


async def scanner_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показує статус фонового сканера + кнопки керування"""
    if scanner is None:
        await update.message.reply_text(
            "❌ Фоновий сканер не запущено.\n"
            "Перевір що `TELEGRAM_CHAT_ID` задано у змінних середовища.",
            parse_mode='Markdown'
        )
        return

    status_emoji = "🟢" if scanner.is_running else "🔴"
    status_text  = "Активний" if scanner.is_running else "Зупинено"

    import time as _time
    if scanner.last_scan_time:
        ago_sec = _time.time() - scanner.last_scan_time
        if ago_sec < 60:
            last_scan = f"{int(ago_sec)} сек тому"
        else:
            last_scan = f"{int(ago_sec / 60)} хв тому"
    else:
        last_scan = "ще не виконувався"

    from analyzers.background_scanner import (
        SCAN_INTERVAL_SECONDS, CONFIDENCE_THRESHOLD, COOLDOWN_MINUTES
    )

    text = (
        f"{status_emoji} *Фоновий сканер: {status_text}*\n\n"
        f"⏱ Інтервал перевірки: кожні {SCAN_INTERVAL_SECONDS // 60} хв\n"
        f"🎯 Порог впевненості: {CONFIDENCE_THRESHOLD}%\n"
        f"🔁 Антидублікат: {COOLDOWN_MINUTES} хв (не повторює той самий сигнал)\n\n"
        f"📊 Останнє сканування: {last_scan}\n"
        f"📡 Знайдено сигналів минулого разу: {scanner.last_scan_results_count}\n"
        f"📤 Всього сповіщень надіслано: {scanner.total_alerts_sent}\n"
    )

    kb = [[
        InlineKeyboardButton(
            "🔴 Вимкнути" if scanner.is_running else "🟢 Увімкнути",
            callback_data="scanner_toggle"
        )
    ]]
    await update.message.reply_text(text, parse_mode='Markdown',
                                     reply_markup=InlineKeyboardMarkup(kb))

# ─── handlers ────────────────────────────────────────────────────────────────

async def handle_coin_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip().upper()
    coin = text.replace("/", "").replace("USDT", "").replace("PERP", "").strip()
    if len(coin) < 2 or len(coin) > 10 or not coin.isalpha():
        await update.message.reply_text(
            "❌ Введи тікер монети: `BTC`, `ETH`, `ADA`",
            parse_mode='Markdown'
        )
        return
    await run_analysis(update, context, coin)


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data.startswith("analyze_"):
        coin = data.replace("analyze_", "")
        await run_analysis(update, context, coin, is_callback=True)
    elif data == "best_signal":
        await run_best_signal(update, context)
    elif data == "menu":
        await start(update, context)
    elif data == "scanner_toggle":
        await handle_scanner_toggle(update, context)


async def handle_scanner_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Перемикач старт/стоп для фонового сканера через кнопку"""
    query = update.callback_query
    if scanner is None:
        await query.message.reply_text("❌ Сканер не інціалізовано (перевір TELEGRAM_CHAT_ID).")
        return

    if scanner.is_running:
        scanner.stop()
        await query.message.reply_text("🔴 Фоновий сканер *зупинено*.", parse_mode='Markdown')
    else:
        scanner.start()
        await query.message.reply_text("🟢 Фоновий сканер *запущено*.", parse_mode='Markdown')

# ─── single coin analysis ─────────────────────────────────────────────────────

async def run_analysis(update, context, coin: str, is_callback: bool = False):
    send = update.callback_query.message.reply_text if is_callback else update.message.reply_text

    loading = await send(
        f"⏳ Аналізую *{coin}/USDT*...\n"
        "🔄 Збираю дані з Binance · Bybit · OKX\n"
        "📊 Розраховую 8 індикаторів...\n"
        "🤖 Запускаю ШІ прогноз...",
        parse_mode='Markdown'
    )
    try:
        result = await analyzer.analyze(coin)
        if result.get("error"):
            await loading.edit_text(
                f"❌ *{coin}* не знайдено на жодній біржі.\n"
                "Перевір назву тікера. Наприклад: BTC, ETH, SOL",
                parse_mode='Markdown'
            )
            return

        report = format_report(result)
        kb = [[
            InlineKeyboardButton("🔄 Оновити", callback_data=f"analyze_{coin}"),
            InlineKeyboardButton("🔥 Кращий сигнал", callback_data="best_signal"),
            InlineKeyboardButton("🏠 Меню", callback_data="menu"),
        ]]
        await loading.edit_text(report, parse_mode='Markdown',
                                reply_markup=InlineKeyboardMarkup(kb))
    except Exception as e:
        logger.error(f"Analysis error for {coin}: {e}")
        await loading.edit_text(
            f"❌ Помилка аналізу *{coin}*. Спробуй ще раз.",
            parse_mode='Markdown'
        )

# ─── best signal scan ─────────────────────────────────────────────────────────

async def run_best_signal(update, context):
    query = update.callback_query
    loading = await query.message.reply_text(
        "🔍 *Сканую ринок...*\n"
        "Перевіряю 15 монет на Binance · Bybit · OKX\n"
        "Це займе ~20-30 секунд ⏳",
        parse_mode='Markdown'
    )

    async def progress(msg: str):
        try:
            await loading.edit_text(msg, parse_mode='Markdown')
        except Exception:
            pass

    try:
        result = await analyzer.find_best_signal(progress_callback=progress)

        if result.get("error"):
            await loading.edit_text(f"❌ {result['error']}")
            return

        scan_info = result.get("scan_info", {})
        top3 = scan_info.get("top3", [])

        # Top-3 рядок
        top3_str = ""
        medals = ["🥇", "🥈", "🥉"]
        for i, t in enumerate(top3[:3]):
            d_emoji = "🟢" if t["direction"] == "LONG" else ("🔴" if t["direction"] == "SHORT" else "⚪")
            top3_str += f"{medals[i]} {t['coin']} {d_emoji} {t['direction']} ({t['confidence']}%)\n"

        report = format_report(result, scan_prefix=(
            f"🔥 *НАЙКРАЩИЙ СИГНАЛ* з {scan_info.get('scanned', 15)} монет\n"
            f"✅ Оброблено: {scan_info.get('valid', 0)} монет\n\n"
            f"🏆 *Топ-3 за передбачуваністю:*\n{top3_str}\n"
        ))

        coin = result.get("coin", "")
        kb = [[
            InlineKeyboardButton("🔄 Оновити сигнал", callback_data=f"analyze_{coin}"),
            InlineKeyboardButton("🔥 Шукати знову", callback_data="best_signal"),
            InlineKeyboardButton("🏠 Меню", callback_data="menu"),
        ]]
        await loading.edit_text(report, parse_mode='Markdown',
                                reply_markup=InlineKeyboardMarkup(kb))
    except Exception as e:
        logger.error(f"Best signal error: {e}")
        await loading.edit_text("❌ Помилка сканування. Спробуй ще раз.")

# ─── format_report ───────────────────────────────────────────────────────────

def format_report(data: dict, scan_prefix: str = "") -> str:
    coin         = data.get("coin", "N/A")
    price        = data.get("price", 0)
    price_change = data.get("price_change_24h", 0)
    volume_24h   = data.get("volume_24h", 0)
    ex_count     = data.get("exchange_count", 0)
    exchanges    = data.get("exchanges", {})

    ind          = data.get("indicators", {})
    rsi          = ind.get("rsi", 0)
    stoch        = ind.get("stoch_rsi", {})
    macd_signal  = ind.get("macd_signal", "N/A")
    bb           = ind.get("bollinger", {})
    bb_pos       = ind.get("bb_position", "N/A")
    atr          = ind.get("atr", 0)
    obv          = ind.get("obv", {})
    volume_info  = ind.get("volume", {})
    trend        = ind.get("trend", {})
    scoring      = ind.get("signal_score", {})
    derivatives  = ind.get("derivatives", {})

    sr           = data.get("support_resistance", {})
    supports     = sr.get("supports", [])
    resistances  = sr.get("resistances", [])

    fg           = data.get("fear_greed", {})
    fg_value     = fg.get("value", 50)
    fg_label     = fg.get("label", "Нейтрально")

    signal       = data.get("signal", {})
    direction    = signal.get("direction", "NEUTRAL")
    confidence   = signal.get("confidence", 0)
    pred_score   = signal.get("predictability_score", 5)
    sl           = signal.get("stop_loss", 0)
    tp1          = signal.get("take_profit_1", 0)
    tp2          = signal.get("take_profit_2", 0)
    key_factor   = signal.get("key_factor", "")

    forecast     = data.get("ai_forecast", {})
    summary      = forecast.get("summary", "N/A")
    upside       = forecast.get("upside_pct", 0)
    downside     = forecast.get("downside_pct", 0)

    news         = data.get("news", [])

    # ── емоджі ────────────────────────────────────────────────────────────────
    if direction == "LONG":
        sig_emoji, sig_text = "🟢", "LONG (Купівля)"
    elif direction == "SHORT":
        sig_emoji, sig_text = "🔴", "SHORT (Продаж)"
    else:
        sig_emoji, sig_text = "⚪", "НЕЙТРАЛЬНИЙ"

    change_emoji = "📈" if price_change > 0 else "📉"
    change_sign  = "+" if price_change > 0 else ""

    rsi_comment  = "перекуплений ⚠️" if rsi > 70 else ("перепроданий 📉" if rsi < 30 else "норма ✅")

    fg_emoji = "🤑" if fg_value >= 75 else ("😊" if fg_value >= 55 else
               ("😐" if fg_value >= 45 else ("😨" if fg_value >= 25 else "😱")))

    # Predictability stars
    stars = "⭐" * min(pred_score, 5) + "☆" * (5 - min(pred_score, 5)) if pred_score <= 5 else \
            "⭐" * 5 + f"+{pred_score - 5}"
    pred_label = ("Слабкий сигнал" if pred_score <= 3 else
                  "Помірний сигнал" if pred_score <= 6 else
                  "Чіткий сигнал ✅" if pred_score <= 8 else "Відмінний сигнал 🔥")

    # Score bar
    score_val = scoring.get("score", 0)
    score_bar = _score_bar(score_val)

    # Volume
    if volume_24h >= 1_000_000_000:
        vol_str = f"${volume_24h / 1e9:.2f}B"
    elif volume_24h >= 1_000_000:
        vol_str = f"${volume_24h / 1e6:.2f}M"
    else:
        vol_str = f"${volume_24h:,.0f}"

    # ATR
    atr_pct = (atr / price * 100) if price else 0
    atr_str = f"${atr:,.4f} ({atr_pct:.2f}%)"

    # Exchange / data source line
    data_source = data.get("data_source", "CoinGecko")
    ex_prices = " | ".join(
        f"{k.upper()}: ${v:,.4f}" for k, v in exchanges.items() if v and v > 0
    )
    if ex_prices:
        ex_line = f"💱 *Дані:* {data_source}\n💹 *Ціна:* {ex_prices}"
    else:
        ex_line = f"💱 *Дані:* {data_source} (агрегат 20+ бірж)"

    # S/R levels
    res_str = " | ".join(f"${r:,.4f}" for r in resistances[:3]) or "N/A"
    sup_str = " | ".join(f"${s:,.4f}" for s in supports[:3]) or "N/A"

    # OBV
    obv_line = f"OBV: {obv.get('trend','N/A')}"
    if obv.get("divergence"):
        obv_line += " ⚠️ дивергенція!"

    # BB squeeze
    squeeze_line = " 🗜️ Squeeze — очікується прорив!" if bb.get("squeeze") else ""

    # Funding Rate + Open Interest 🆕
    funding_line = ""
    funding_rate = derivatives.get("funding_rate")
    oi_trend     = derivatives.get("oi_trend", "flat")
    open_interest = derivatives.get("open_interest")
    if funding_rate is not None:
        fr_pct = funding_rate * 100
        fr_emoji = "🟢" if fr_pct < -0.02 else ("🔴" if fr_pct > 0.04 else "⚪")
        oi_label = {"rising": "росте 📈", "falling": "спадає 📉", "flat": "стабільний ⚪"}.get(oi_trend, "—")
        oi_str = f" | OI: ${open_interest/1e6:.1f}M ({oi_label})" if open_interest else ""
        funding_line = f"\n💸 *Funding:* {fr_emoji} `{fr_pct:+.4f}%`{oi_str}\n"

    # News
    news_section = ""
    if news:
        news_section = "\n📰 *Новини:*\n"
        for item in news[:3]:
            s = item.get("sentiment", "neutral")
            s_e = "🟢" if s == "positive" else ("🔴" if s == "negative" else "⚪")
            src = item.get("source", "")
            title = item.get("title", "")[:75]
            news_section += f"{s_e} [{src}] {title}...\n"

    # Key factor line
    kf_line = f"\n💡 *Ключовий фактор:* _{key_factor}_\n" if key_factor else ""

    report = (
        f"{scan_prefix}"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"🪙 *{coin}/USDT* — Ф'ючерс\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"💰 *Ціна:* ${price:,.6f} {change_emoji} {change_sign}{price_change:.2f}%\n"
        f"📦 *Обʼєм 24г:* {vol_str}\n"
        f"📏 *ATR (14):* {atr_str}\n"
        f"{ex_line}\n"
        f"📊 *Тренд:* {trend.get('label', 'N/A')}\n\n"

        f"━━ 📈 *ІНДИКАТОРИ* ━━\n"
        f"• RSI (14): `{rsi:.1f}` — {rsi_comment}\n"
        f"• Stoch RSI: `{stoch.get('k', 50):.0f}/{stoch.get('d', 50):.0f}` — {stoch.get('zone', 'neutral')}\n"
        f"• MACD: `{macd_signal}`\n"
        f"• Bollinger: {bb_pos}{squeeze_line}\n"
        f"• {obv_line}\n"
        f"• Обʼєм: {volume_info.get('trend', 'N/A')} (×{volume_info.get('ratio', 1):.1f})\n\n"

        f"━━ 🎯 *СКОРИНГ* ━━\n"
        f"{score_bar} `{score_val:+.1f}/10`\n"
        f"🟢 Бичачих: {scoring.get('bullish_signals', 0)}  |  "
        f"🔴 Ведмежих: {scoring.get('bearish_signals', 0)}\n\n"

        f"━━ 😨 *СТРАХ/ЖАДІБНІСТЬ* ━━\n"
        f"{fg_emoji} `{fg_value}/100` — {fg_label}\n"
        f"{funding_line}\n"

        f"━━ 📐 *РІВНІ* ━━\n"
        f"🟥 Опір:      {res_str}\n"
        f"🔸 Pivot:     ${sr.get('pivot', price):,.4f}\n"
        f"🟩 Підтримка: {sup_str}\n\n"

        f"━━ {sig_emoji} *СИГНАЛ* ━━\n"
        f"*{sig_text}*  |  Впевненість: *{confidence}%*\n"
        f"📡 Передбачуваність: {stars} *{pred_score}/10* — {pred_label}\n"
        f"🛑 Stop-Loss:    `${sl:,.6f}`\n"
        f"🎯 Take-Profit 1: `${tp1:,.6f}`\n"
        f"🎯 Take-Profit 2: `${tp2:,.6f}`\n"
        f"{kf_line}\n"

        f"━━ 🤖 *ШІ ПРОГНОЗ (6г)* ━━\n"
        f"⬆️ Потенціал: *+{upside:.1f}%*  |  ⬇️ Ризик: *-{downside:.1f}%*\n\n"
        f"_{summary}_\n"
        f"{news_section}\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"⚠️ _Не є фінансовою порадою_"
    )
    return report


def _score_bar(score: float) -> str:
    """Візуальна шкала скорингу від -10 до +10"""
    normalized = int((score + 10) / 20 * 10)  # 0..10
    normalized = max(0, min(10, normalized))
    bar = ""
    for i in range(10):
        if i < normalized:
            bar += "🟩" if score > 0 else "🟥"
        else:
            bar += "⬜"
    return bar

# ─── lifecycle hooks для фонового сканера ─────────────────────────────────

async def post_init(application):
    """
    Викликається PTB одразу після старту event loop, перед run_polling.
    Це єдине правильне місце для запуску asyncio.create_task() — до цього
    моменту event loop ще не існує, тому create_task() впав би з помилкою.
    """
    global scanner

    if not SCANNER_ENABLED:
        logger.info("ℹ️ Фоновий сканер вимкнено (SCANNER_ENABLED=false)")
        return

    if not TELEGRAM_CHAT_ID:
        logger.warning(
            "⚠️ TELEGRAM_CHAT_ID не задано — фоновий сканер НЕ запущено. "
            "Напиши /start боту і подивись лог для chat_id, потім задай "
            "TELEGRAM_CHAT_ID у змінних середовища і передеплой."
        )
        return

    scanner = BackgroundScanner(
        bot=application.bot,
        chat_id=TELEGRAM_CHAT_ID,
        analyzer=analyzer,  # спільний MarketAnalyzer — одна HTTP-сесія
    )
    scanner.start()
    logger.info(f"✅ Фоновий сканер запущено для chat_id={TELEGRAM_CHAT_ID}")


async def post_shutdown(application):
    """Коректно зупиняє сканер і закриває HTTP-сесію при вимкненні бота"""
    global scanner
    if scanner:
        scanner.stop()
    try:
        await analyzer.exchange.close()
    except Exception:
        pass
    logger.info("👋 Bot shutdown complete")

# ─── main ────────────────────────────────────────────────────────────────────

def main():
    app = (
        Application.builder()
        .token(TELEGRAM_TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("scanner", scanner_command))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_coin_input))
    logger.info("✅ Bot started!")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
