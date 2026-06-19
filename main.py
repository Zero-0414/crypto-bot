"""
Точка входу для Render.com

Render вимагає HTTP-сервер щоб деплой вважався успішним.
Тому запускаємо Flask health-сервер і Telegram бота в окремих потоках.
UptimeRobot пінгує /health кожні 5 хвилин → бот не засинає.
"""
import os
import threading
import logging
from flask import Flask

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ─── Flask health server ──────────────────────────────────────────────────────

health_app = Flask(__name__)

@health_app.route("/")
def root():
    return "🤖 Crypto Bot is running!", 200

@health_app.route("/health")
def health():
    scanner_info = {"running": False, "alerts_sent": 0}
    try:
        import bot as bot_module
        if bot_module.scanner:
            scanner_info = {
                "running": bot_module.scanner.is_running,
                "alerts_sent": bot_module.scanner.total_alerts_sent,
                "last_scan_results": bot_module.scanner.last_scan_results_count,
            }
    except Exception:
        pass
    return {"status": "ok", "bot": "running", "scanner": scanner_info}, 200

def run_health_server():
    port = int(os.environ.get("PORT", 8080))
    logger.info(f"Health server starting on port {port}")
    health_app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)

# ─── Telegram bot ─────────────────────────────────────────────────────────────

def run_bot():
    """Запускає Telegram бота (з bot.py)"""
    import bot
    bot.main()

# ─── Main ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Запускаємо health server у фоновому потоці
    health_thread = threading.Thread(target=run_health_server, daemon=True)
    health_thread.start()
    logger.info("✅ Health server started")

    # Запускаємо бота в основному потоці
    logger.info("✅ Starting Telegram bot...")
    run_bot()
