"""
Claude AI-powered market analysis — покращена версія.

Зміни:
  • Промпт передає signal_score + reasons → AI бачить готовий технічний вердикт
  • AI фокусується на інтерпретації, а не на розрахунках
  • ATR-based SL/TP замість фіксованих відсотків
  • Додано predictability_score — наскільки передбачуваний рух
"""
import json
import logging
import aiohttp
from config import ANTHROPIC_API_KEY, CLAUDE_MODEL, FORECAST_HOURS

logger = logging.getLogger(__name__)


class AIAnalyzer:

    def __init__(self):
        self.api_url = "https://api.anthropic.com/v1/messages"
        self.headers = {
            "Content-Type": "application/json",
            "x-api-key": ANTHROPIC_API_KEY,
            "anthropic-version": "2023-06-01"
        }

    async def analyze(self, market_data: dict) -> dict:
        prompt = self._build_prompt(market_data)
        try:
            async with aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=35)
            ) as session:
                payload = {
                    "model": CLAUDE_MODEL,
                    "max_tokens": 1200,
                    "messages": [{"role": "user", "content": prompt}]
                }
                async with session.post(self.api_url, json=payload, headers=self.headers) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        text = data["content"][0]["text"]
                        return self._parse_response(text, market_data)
                    else:
                        logger.error(f"Claude API {resp.status}: {await resp.text()}")
                        return self._fallback_analysis(market_data)
        except Exception as e:
            logger.error(f"AI error: {e}")
            return self._fallback_analysis(market_data)

    def _build_prompt(self, d: dict) -> str:
        coin         = d.get("coin", "BTC")
        price        = d.get("price", 0)
        change_24h   = d.get("price_change_24h", 0)
        volume       = d.get("volume_24h", 0)
        indicators   = d.get("indicators", {})
        rsi          = indicators.get("rsi", 50)
        stoch        = indicators.get("stoch_rsi", {})
        macd         = indicators.get("macd", {})
        bb           = indicators.get("bollinger", {})
        atr          = indicators.get("atr", 0)
        obv          = indicators.get("obv", {})
        volume_info  = indicators.get("volume", {})
        trend        = indicators.get("trend", {})
        sr           = indicators.get("support_resistance", {})
        scoring      = indicators.get("signal_score", {})
        fg           = d.get("fear_greed", {})
        news         = d.get("news", [])
        exchanges    = d.get("exchanges", {})

        reasons_str = "\n".join(f"  • {r}" for r in scoring.get("reasons", []))
        news_str = "\n".join(
            f"  [{n.get('sentiment','?').upper()}] {n.get('title','')[:100]}"
            for n in news[:3]
        ) or "  Немає новин"

        ex_str = ", ".join(
            f"{k.upper()}: ${v:,.4f}" for k, v in exchanges.items() if v
        )

        supports    = sr.get("supports", [])
        resistances = sr.get("resistances", [])

        return f"""Ти — старший трейдер криптовалютних ф'ючерсів із 10-річним досвідом.
Технічний аналіз вже виконано автоматично. Твоє завдання — інтерпретувати дані
і надати ТОЧНИЙ торговий прогноз на наступні {FORECAST_HOURS} годин.

══════════════════════════════════
МОНЕТА: {coin}/USDT PERPETUAL
══════════════════════════════════
Ціна: ${price:,.6f}
Зміна 24г: {change_24h:+.2f}%
Обʼєм 24г: ${volume:,.0f}
ATR (14): ${atr:,.6f}  ← використовуй для SL/TP
Біржі: {ex_str}

── ТЕХНІЧНІ ІНДИКАТОРИ ──
RSI (14):       {rsi:.1f}
Stoch RSI K/D:  {stoch.get('k', 50):.1f} / {stoch.get('d', 50):.1f}  (зона: {stoch.get('zone', 'neutral')})
MACD:           {macd.get('interpretation', 'N/A')}
  Гістограма:   {macd.get('histogram', 0):+.6f}  (зростає: {macd.get('hist_growing', False)})
Bollinger %B:   {bb.get('percent_b', 50):.1f}%  ({bb.get('position', 'N/A')})
  Bandwidth:    {bb.get('bandwidth', 0):.1f}%  (squeeze: {bb.get('squeeze', False)})
Тренд EMA:      {trend.get('label', 'N/A')}  (сила: {trend.get('strength', 0)}/6)
OBV тренд:      {obv.get('trend', 'N/A')}  (дивергенція: {obv.get('divergence', False)})
Обʼєм:         {volume_info.get('trend', 'N/A')}  (ratio: {volume_info.get('ratio', 1):.2f}x)

── АВТОМАТИЧНИЙ СКОРИНГ ──
Загальний бал: {scoring.get('score', 0):+.1f} / 10
Бичачих сигналів: {scoring.get('bullish_signals', 0)}
Ведмежих сигналів: {scoring.get('bearish_signals', 0)}
Попередній сигнал: {scoring.get('direction', 'NEUTRAL')} (впевненість {scoring.get('confidence', 50)}%)
Причини:
{reasons_str}

── РІВНІ ──
Опір:      {', '.join(f'${r:,.6f}' for r in resistances[:3])}
Підтримка: {', '.join(f'${s:,.6f}' for s in supports[:3])}
Pivot:     ${sr.get('pivot', price):,.6f}

── СЕНТИМЕНТ ──
Fear & Greed: {fg.get('value', 50)}/100 ({fg.get('label', 'Нейтрально')})

── НОВИНИ ──
{news_str}

══════════════════════════════════
ІНСТРУКЦІЇ:
1. Враховуй ВСІ дані вище
2. ATR = ${atr:,.6f} — базуй SL на 1.5×ATR, TP1 на 2×ATR, TP2 на 3.5×ATR
3. Якщо є дивергенція OBV або BB Squeeze — враховуй це у прогнозі
4. predictability_score: 1-10 (10 = дуже чіткий сигнал, мало шуму)
5. Відповідь ТІЛЬКИ у JSON, без markdown, без пояснень поза JSON

{{
  "signal": "LONG" | "SHORT" | "NEUTRAL",
  "confidence": 0-100,
  "predictability_score": 1-10,
  "upside_pct": число (очікуване зростання % за {FORECAST_HOURS}г),
  "downside_pct": число (ризик падіння % за {FORECAST_HOURS}г),
  "stop_loss_pct": число (% від ціни для SL, позитивне),
  "take_profit_1_pct": число (% для TP1, позитивне),
  "take_profit_2_pct": число (% для TP2, позитивне),
  "key_factor": "Найголовніший фактор цього сигналу (1 речення)",
  "summary": "Прогноз 2-3 речення українською. Стан ринку + очікуваний рух + умова що скасує сигнал."
}}"""

    def _parse_response(self, text: str, market_data: dict) -> dict:
        try:
            text = text.strip()
            if "```json" in text:
                text = text.split("```json")[1].split("```")[0]
            elif "```" in text:
                text = text.split("```")[1].split("```")[0]
            # Find JSON object
            start = text.find("{")
            end   = text.rfind("}") + 1
            if start >= 0 and end > start:
                text = text[start:end]
            parsed = json.loads(text)

            price   = market_data.get("price", 0)
            signal  = parsed.get("signal", "NEUTRAL").upper()
            conf    = min(100, max(0, int(parsed.get("confidence", 50))))
            pred    = min(10, max(1, int(parsed.get("predictability_score", 5))))

            sl_pct  = abs(float(parsed.get("stop_loss_pct", 2.0)))
            tp1_pct = abs(float(parsed.get("take_profit_1_pct", 3.0)))
            tp2_pct = abs(float(parsed.get("take_profit_2_pct", 6.0)))

            if signal == "LONG":
                sl  = price * (1 - sl_pct / 100)
                tp1 = price * (1 + tp1_pct / 100)
                tp2 = price * (1 + tp2_pct / 100)
            elif signal == "SHORT":
                sl  = price * (1 + sl_pct / 100)
                tp1 = price * (1 - tp1_pct / 100)
                tp2 = price * (1 - tp2_pct / 100)
            else:
                sl  = price * 0.98
                tp1 = price * 1.03
                tp2 = price * 1.06

            return {
                "direction":            signal,
                "confidence":           conf,
                "predictability_score": pred,
                "upside_pct":           abs(float(parsed.get("upside_pct", 3.0))),
                "downside_pct":         abs(float(parsed.get("downside_pct", 4.0))),
                "stop_loss":            round(sl, 6),
                "take_profit_1":        round(tp1, 6),
                "take_profit_2":        round(tp2, 6),
                "key_factor":           parsed.get("key_factor", ""),
                "summary":              parsed.get("summary", "Аналіз завершено."),
            }
        except Exception as e:
            logger.error(f"Parse error: {e} | text: {text[:300]}")
            return self._fallback_analysis(market_data)

    def _fallback_analysis(self, market_data: dict) -> dict:
        """Технічний fallback якщо Claude недоступний"""
        ind     = market_data.get("indicators", {})
        scoring = ind.get("signal_score", {})
        price   = market_data.get("price", 0)
        atr     = ind.get("atr", price * 0.02)
        rsi     = ind.get("rsi", 50)
        change  = market_data.get("price_change_24h", 0)

        direction = scoring.get("direction", "NEUTRAL")
        conf      = scoring.get("confidence", 35)

        if direction == "LONG":
            sl  = price - 1.5 * atr
            tp1 = price + 2.0 * atr
            tp2 = price + 3.5 * atr
            summary = f"Технічний скоринг вказує на LONG. RSI={rsi:.0f}, зміна={change:+.1f}%."
        elif direction == "SHORT":
            sl  = price + 1.5 * atr
            tp1 = price - 2.0 * atr
            tp2 = price - 3.5 * atr
            summary = f"Технічний скоринг вказує на SHORT. RSI={rsi:.0f}, зміна={change:+.1f}%."
        else:
            sl  = price - 1.5 * atr
            tp1 = price + 2.0 * atr
            tp2 = price + 3.5 * atr
            summary = f"Ринок в зоні невизначеності. Дочекайся чіткого сигналу."

        atr_pct = (atr / price * 100) if price else 2
        return {
            "direction":            direction,
            "confidence":           conf,
            "predictability_score": 4,
            "upside_pct":           round(atr_pct * 2, 1),
            "downside_pct":         round(atr_pct * 1.5, 1),
            "stop_loss":            round(sl, 6),
            "take_profit_1":        round(tp1, 6),
            "take_profit_2":        round(tp2, 6),
            "key_factor":           "Технічний скоринг (AI недоступний)",
            "summary":              summary,
        }
