"""
Configuration file — замінити на свої API ключі
"""
import os

# ============================================
# TELEGRAM
# ============================================
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")

# chat_id користувача, якому фоновий сканер надсилатиме авто-сигнали.
# Як отримати: напиши боту /start, потім подивись лог бота — там буде
# рядок "Chat ID: 123456789" (бот логує chat_id при першому /start),
# або зайди на https://api.telegram.org/bot<TOKEN>/getUpdates і знайди
# поле "chat":{"id": ...} у відповіді.
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

# ============================================
# ANTHROPIC (Claude API) — для ШІ аналізу
# ============================================
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

# ============================================
# CRYPTO ДАНІ — CoinGecko API
# ============================================
# COINGECKO_API_KEY — опціональний, але СИЛЬНО рекомендований.
#
# Без ключа (keyless public API): ліміт лише 5-15 запитів/хвилину —
# цього недостатньо навіть для аналізу однієї монети (4 паралельні запити)
# і тим більше для сканування 15 монет — звідси "не завжди знаходить
# монети" і помилки 429 Too Many Requests.
#
# З безкоштовним Demo-ключем (без картки!): стабільно 100 запитів/хв,
# 10 000 запитів/місяць — достатньо і для ручного аналізу, і для
# фонового сканера кожні 5 хвилин.
#
# Як отримати за 2 хвилини:
#   1. https://www.coingecko.com/en/api/pricing → "Create Free Account"
#   2. Підтвердь email, зайди в Developer Dashboard → Create New Key
#   3. Скопіюй ключ (виглядає як CG-xxxxxxxxxxxxxxxxxxxxxxxx)
#   4. export COINGECKO_API_KEY="CG-..."
COINGECKO_API_KEY = os.getenv("COINGECKO_API_KEY")

# ============================================
# FEAR & GREED INDEX — безкоштовно, без ключа
# ============================================
FEAR_GREED_URL = "https://api.alternative.me/fng/"

# ============================================
# НОВИНИ — всі джерела безкоштовні, без ключів
# cryptocurrency.cv  — JSON API, 200+ джерел
# CoinTelegraph RSS / CoinDesk RSS / Decrypt RSS
# ============================================

# ============================================
# НАЛАШТУВАННЯ АНАЛІЗУ
# ============================================
# Свічки беруться з CoinGecko /coins/{id}/ohlc?days=30 → автоматично
# 4-годинна гранулярність (~180 свічок за місяць). Параметр days
# обмежений фіксованим набором CoinGecko (1/7/14/30/90/180/365),
# міняти треба прямо в exchange_fetcher.py, а не тут.
FORECAST_HOURS     = 6       # Горизонт прогнозу (годин)
DEFAULT_RISK_PCT   = 2.0     # % ризику для стоп-лосс

# ============================================
# ФОНОВИЙ СКАНЕР — постійний моніторинг ринку
# ============================================
SCANNER_ENABLED              = os.getenv("SCANNER_ENABLED", "true").lower() == "true"
SCANNER_INTERVAL_SECONDS     = int(os.getenv("SCANNER_INTERVAL_SECONDS", "300"))  # 5 хв
SCANNER_CONFIDENCE_THRESHOLD = int(os.getenv("SCANNER_CONFIDENCE_THRESHOLD", "70"))
SCANNER_COOLDOWN_MINUTES     = int(os.getenv("SCANNER_COOLDOWN_MINUTES", "60"))

# Claude model
CLAUDE_MODEL = "claude-sonnet-4-6"
