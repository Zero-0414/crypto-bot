"""
Technical indicators — розширена версія з підвищеною точністю сигналів.

Нові компоненти:
  • Stochastic RSI — точніше визначення зон перекупленості/перепроданості
  • ATR (Average True Range) — динамічні стоп-лоси відносно волатильності
  • EMA 9/21/50/200 — мульти-таймфреймовий тренд
  • OBV (On-Balance Volume) — підтвердження тренду обʼємом
  • Система балів (Signal Scoring) — агрегований бал від -10 до +10
  • Confluence Score — скільки індикаторів підтверджують один напрям
"""
import logging
from typing import List, Dict

logger = logging.getLogger(__name__)


class TechnicalIndicators:

    # ─── RSI ─────────────────────────────────────────────────────────────────

    @staticmethod
    def calculate_rsi(closes: List[float], period: int = 14) -> float:
        if len(closes) < period + 1:
            return 50.0
        gains, losses = [], []
        for i in range(1, len(closes)):
            d = closes[i] - closes[i - 1]
            gains.append(max(d, 0))
            losses.append(max(-d, 0))
        ag = sum(gains[:period]) / period
        al = sum(losses[:period]) / period
        for i in range(period, len(gains)):
            ag = (ag * (period - 1) + gains[i]) / period
            al = (al * (period - 1) + losses[i]) / period
        if al == 0:
            return 100.0
        return round(100 - (100 / (1 + ag / al)), 2)

    # ─── Stochastic RSI ──────────────────────────────────────────────────────

    @staticmethod
    def calculate_stoch_rsi(closes: List[float], rsi_period: int = 14, stoch_period: int = 14) -> Dict:
        """Stochastic RSI — більш чутливий до розворотів ніж звичайний RSI"""
        if len(closes) < rsi_period + stoch_period + 5:
            return {"k": 50.0, "d": 50.0, "zone": "neutral"}
        rsi_values = []
        for i in range(rsi_period, len(closes)):
            rsi_values.append(TechnicalIndicators.calculate_rsi(closes[:i + 1], rsi_period))
        if len(rsi_values) < stoch_period:
            return {"k": 50.0, "d": 50.0, "zone": "neutral"}
        window = rsi_values[-stoch_period:]
        min_rsi, max_rsi = min(window), max(window)
        if max_rsi == min_rsi:
            k = 50.0
        else:
            k = ((rsi_values[-1] - min_rsi) / (max_rsi - min_rsi)) * 100
        d_window = rsi_values[-3:] if len(rsi_values) >= 3 else rsi_values
        d_vals = []
        for j in range(len(d_window)):
            w = rsi_values[-(len(d_window)) + j - stoch_period + 1: -(len(d_window)) + j + 1]
            if len(w) >= stoch_period:
                mn, mx = min(w), max(w)
                d_vals.append(((d_window[j] - mn) / (mx - mn) * 100) if mx != mn else 50.0)
        d = sum(d_vals) / len(d_vals) if d_vals else k
        zone = "overbought" if k > 80 else ("oversold" if k < 20 else "neutral")
        return {"k": round(k, 1), "d": round(d, 1), "zone": zone}

    # ─── EMA ─────────────────────────────────────────────────────────────────

    @staticmethod
    def calculate_ema(values: List[float], period: int) -> List[float]:
        if len(values) < period:
            return values[:]
        k = 2 / (period + 1)
        ema = [sum(values[:period]) / period]
        for v in values[period:]:
            ema.append(v * k + ema[-1] * (1 - k))
        return ema

    # ─── MACD ────────────────────────────────────────────────────────────────

    @staticmethod
    def calculate_macd(closes: List[float]) -> Dict:
        if len(closes) < 35:
            return {"macd": 0, "signal_line": 0, "histogram": 0,
                    "interpretation": "нейтральний ⚪", "cross": None}
        ema12 = TechnicalIndicators.calculate_ema(closes, 12)
        ema26 = TechnicalIndicators.calculate_ema(closes, 26)
        ml = min(len(ema12), len(ema26))
        macd_line = [ema12[-ml + i] - ema26[-ml + i] for i in range(ml)]
        sig_line = TechnicalIndicators.calculate_ema(macd_line, 9)
        hist = macd_line[-1] - sig_line[-1]
        hist_prev = macd_line[-2] - sig_line[-2] if len(macd_line) > 1 else hist
        cross = None
        if macd_line[-1] > sig_line[-1] and macd_line[-2] <= sig_line[-2]:
            interp = "бичачий перетин 🟢"
            cross = "bullish"
        elif macd_line[-1] < sig_line[-1] and macd_line[-2] >= sig_line[-2]:
            interp = "ведмежий перетин 🔴"
            cross = "bearish"
        elif macd_line[-1] > 0:
            interp = "вище нуля (бичачий) 📈"
        elif macd_line[-1] < 0:
            interp = "нижче нуля (ведмежий) 📉"
        else:
            interp = "нейтральний ⚪"
        hist_growing = hist > hist_prev
        return {
            "macd": round(macd_line[-1], 6),
            "signal_line": round(sig_line[-1], 6),
            "histogram": round(hist, 6),
            "hist_growing": hist_growing,
            "interpretation": interp,
            "cross": cross
        }

    # ─── Bollinger Bands ─────────────────────────────────────────────────────

    @staticmethod
    def calculate_bollinger_bands(closes: List[float], period: int = 20, std_dev: float = 2.0) -> Dict:
        if len(closes) < period:
            p = closes[-1] if closes else 0
            return {"upper": p * 1.02, "middle": p, "lower": p * 0.98,
                    "position": "middle", "bandwidth": 4.0, "percent_b": 50.0, "squeeze": False}
        recent = closes[-period:]
        mid = sum(recent) / period
        std = (sum((x - mid) ** 2 for x in recent) / period) ** 0.5
        upper = mid + std_dev * std
        lower = mid - std_dev * std
        cur = closes[-1]
        pct_b = ((cur - lower) / (upper - lower) * 100) if upper != lower else 50.0
        bw = ((upper - lower) / mid * 100) if mid != 0 else 0
        # Squeeze: bandwidth < 4% = consolidation, breakout likely
        squeeze = bw < 4.0
        if cur >= upper:
            pos = "вище верхньої межі (перекуплений)"
        elif cur >= mid + (upper - mid) * 0.5:
            pos = "у верхній половині"
        elif cur <= lower:
            pos = "нижче нижньої межі (перепроданий)"
        elif cur <= mid - (mid - lower) * 0.5:
            pos = "у нижній половині"
        else:
            pos = "біля середньої лінії"
        return {
            "upper": round(upper, 6),
            "middle": round(mid, 6),
            "lower": round(lower, 6),
            "position": pos,
            "bandwidth": round(bw, 2),
            "percent_b": round(pct_b, 1),
            "squeeze": squeeze
        }

    # ─── ATR ─────────────────────────────────────────────────────────────────

    @staticmethod
    def calculate_atr(klines: List[Dict], period: int = 14) -> float:
        """Average True Range — для точних стоп-лосів"""
        if len(klines) < period + 1:
            closes = [k["close"] for k in klines]
            return closes[-1] * 0.02 if closes else 0
        trs = []
        for i in range(1, len(klines)):
            h = klines[i]["high"]
            l = klines[i]["low"]
            pc = klines[i - 1]["close"]
            trs.append(max(h - l, abs(h - pc), abs(l - pc)))
        atr = sum(trs[:period]) / period
        for tr in trs[period:]:
            atr = (atr * (period - 1) + tr) / period
        return round(atr, 6)

    # ─── OBV ─────────────────────────────────────────────────────────────────

    @staticmethod
    def calculate_obv(klines: List[Dict]) -> Dict:
        """On-Balance Volume — підтвердження тренду обʼємом"""
        if len(klines) < 5:
            return {"trend": "neutral", "divergence": False}
        obv = 0
        obvs = []
        for i in range(1, len(klines)):
            if klines[i]["close"] > klines[i - 1]["close"]:
                obv += klines[i]["volume"]
            elif klines[i]["close"] < klines[i - 1]["close"]:
                obv -= klines[i]["volume"]
            obvs.append(obv)
        if len(obvs) < 10:
            return {"trend": "neutral", "divergence": False}
        obv_recent = sum(obvs[-5:]) / 5
        obv_prev = sum(obvs[-10:-5]) / 5
        closes_recent = sum(k["close"] for k in klines[-5:]) / 5
        closes_prev = sum(k["close"] for k in klines[-10:-5]) / 5
        obv_up = obv_recent > obv_prev
        price_up = closes_recent > closes_prev
        # Divergence: price and OBV move in opposite directions
        divergence = (obv_up and not price_up) or (not obv_up and price_up)
        trend = "bullish" if obv_up else "bearish"
        return {"trend": trend, "divergence": divergence, "current": round(obv, 0)}

    # ─── Volume ──────────────────────────────────────────────────────────────

    @staticmethod
    def analyze_volume(klines: List[Dict]) -> Dict:
        if not klines or len(klines) < 20:
            return {"trend": "недостатньо даних", "spike": False, "avg_volume": 0, "ratio": 1.0}
        vols = [k["volume"] for k in klines]
        avg = sum(vols[:-5]) / max(len(vols[:-5]), 1)
        cur = vols[-1]
        ratio = cur / avg if avg > 0 else 1
        if ratio > 2.5:
            trend = "різкий сплеск 🔥"
            spike = True
        elif ratio > 1.5:
            trend = "підвищений 📊"
            spike = True
        elif ratio < 0.5:
            trend = "низький ⚠️"
            spike = False
        else:
            trend = "нормальний ✅"
            spike = False
        return {"trend": trend, "spike": spike, "ratio": round(ratio, 2),
                "avg_volume": round(avg, 2), "current_volume": round(cur, 2)}

    # ─── Support / Resistance ────────────────────────────────────────────────

    @staticmethod
    def calculate_support_resistance(klines: List[Dict], price: float) -> Dict:
        if len(klines) < 20:
            return {"supports": [price * 0.97, price * 0.95],
                    "resistances": [price * 1.03, price * 1.05], "pivot": price}
        data = klines[-60:]
        highs = [k["high"] for k in data]
        lows  = [k["low"]  for k in data]
        pivot = (highs[-1] + lows[-1] + data[-1]["close"]) / 3
        r1 = 2 * pivot - lows[-1]
        r2 = pivot + (highs[-1] - lows[-1])
        s1 = 2 * pivot - highs[-1]
        s2 = pivot - (highs[-1] - lows[-1])
        local_h, local_l = [], []
        for i in range(3, len(highs) - 3):
            if highs[i] == max(highs[i - 3:i + 4]):
                local_h.append(highs[i])
            if lows[i] == min(lows[i - 3:i + 4]):
                local_l.append(lows[i])
        res_raw = sorted(set([round(r1, 6), round(r2, 6)] + [round(h, 6) for h in local_h[-4:]]))
        sup_raw = sorted(set([round(s1, 6), round(s2, 6)] + [round(l, 6) for l in local_l[-4:]]), reverse=True)
        resistances = [r for r in res_raw if r > price * 1.001][:3]
        supports    = [s for s in sup_raw if s < price * 0.999][:3]
        if not resistances:
            resistances = [round(price * 1.03, 6), round(price * 1.06, 6)]
        if not supports:
            supports = [round(price * 0.97, 6), round(price * 0.94, 6)]
        return {"supports": supports, "resistances": resistances, "pivot": round(pivot, 6)}

    # ─── Trend ───────────────────────────────────────────────────────────────

    @staticmethod
    def determine_trend(closes: List[float]) -> Dict:
        if len(closes) < 20:
            return {"label": "Нейтральний ⚪", "strength": 0, "direction": "neutral"}
        ema9  = TechnicalIndicators.calculate_ema(closes, 9)
        ema21 = TechnicalIndicators.calculate_ema(closes, 21)
        ema50 = TechnicalIndicators.calculate_ema(closes, 50) if len(closes) >= 50 else []
        ema200= TechnicalIndicators.calculate_ema(closes, 200) if len(closes) >= 200 else []
        cur = closes[-1]
        e9  = ema9[-1]  if ema9  else cur
        e21 = ema21[-1] if ema21 else cur
        e50 = ema50[-1] if ema50 else cur
        e200= ema200[-1]if ema200 else cur
        bull = sum([cur > e9, cur > e21, cur > e50, cur > e200,
                    e9 > e21, e21 > e50])
        bear = sum([cur < e9, cur < e21, cur < e50, cur < e200,
                    e9 < e21, e21 < e50])
        strength = bull - bear  # -6 to +6
        if strength >= 5:
            label = "Сильний висхідний тренд 📈🟢"
            direction = "bullish"
        elif strength >= 3:
            label = "Помірно висхідний 📈"
            direction = "bullish"
        elif strength >= 1:
            label = "Слабко висхідний ↗️"
            direction = "bullish"
        elif strength <= -5:
            label = "Сильний низхідний тренд 📉🔴"
            direction = "bearish"
        elif strength <= -3:
            label = "Помірно низхідний 📉"
            direction = "bearish"
        elif strength <= -1:
            label = "Слабко низхідний ↘️"
            direction = "bearish"
        else:
            label = "Бічний рух / консолідація ⚪"
            direction = "neutral"
        return {"label": label, "strength": strength, "direction": direction,
                "ema9": round(e9, 6), "ema21": round(e21, 6)}

    # ─── Signal Scoring ──────────────────────────────────────────────────────

    @staticmethod
    def compute_signal_score(rsi: float, stoch_rsi: Dict, macd: Dict,
                              bb: Dict, volume: Dict, trend: Dict,
                              obv: Dict, price_change: float,
                              derivatives: Dict = None) -> Dict:
        """
        Комплексна система балів (-10 до +10).

        Зміни (2026): прибрано подвійну вагу RSI+StochRSI (вони вимірюють
        одне й те саме — momentum), натомість додано funding rate і open
        interest, які зараз ключові для розуміння позиціонування на
        ф'ючерсному ринку (де відбувається 80%+ обʼєму крипто-торгів).

        Категорії (кожна = одна "незалежна думка" про ринок):
          1. Momentum    (RSI + StochRSI разом, макс 2.5)  — не дублюємо вагу
          2. MACD         (тренд-момент перетин, макс 2.0)
          3. Bollinger    (волатильність/позиція, макс 1.5)
          4. EMA Trend    (структура тренду, макс 2.0)
          5. Volume       (підтвердження обʼємом, макс 1.0)
          6. OBV          (накопичення/розподіл, макс 0.5)
          7. Funding/OI   (позиціонування деривативів, макс 2.0) 🆕
          8. Momentum 24h (швидкість руху, макс 0.5)
        """
        derivatives = derivatives or {}
        score = 0.0
        reasons = []

        # 1. MOMENTUM: RSI + StochRSI об'єднані в одну категорію (не дублюємо)
        #    Якщо обидва згодні — це сильніший сигнал, ніж кожен окремо,
        #    але максимум все одно обмежений щоб не переважував інші фактори.
        sk = stoch_rsi.get("k", 50)
        sd = stoch_rsi.get("d", 50)
        momentum_score = 0.0
        if rsi < 30:
            momentum_score += 1.2
        elif rsi < 40:
            momentum_score += 0.6
        elif rsi > 70:
            momentum_score -= 1.2
        elif rsi > 60:
            momentum_score -= 0.6

        if sk < 20 and sk > sd:
            momentum_score += 1.3  # розворот вгору з перепроданості
        elif sk < 20:
            momentum_score += 0.5
        elif sk > 80 and sk < sd:
            momentum_score -= 1.3  # розворот вниз з перекупленості
        elif sk > 80:
            momentum_score -= 0.5

        momentum_score = max(-2.5, min(2.5, momentum_score))
        score += momentum_score
        if momentum_score >= 1.5:
            reasons.append(f"RSI={rsi:.0f} + StochRSI={sk:.0f} — узгоджена перепроданість 🟢")
        elif momentum_score >= 0.6:
            reasons.append(f"RSI={rsi:.0f} помірно перепроданий")
        elif momentum_score <= -1.5:
            reasons.append(f"RSI={rsi:.0f} + StochRSI={sk:.0f} — узгоджена перекупленість 🔴")
        elif momentum_score <= -0.6:
            reasons.append(f"RSI={rsi:.0f} помірно перекуплений")

        # 2. MACD (вага: 2.0)
        cross = macd.get("cross")
        if cross == "bullish":
            score += 2.0; reasons.append("MACD бичачий перетин 🟢")
        elif cross == "bearish":
            score -= 2.0; reasons.append("MACD ведмежий перетин 🔴")
        elif macd.get("macd", 0) > 0 and macd.get("hist_growing", False):
            score += 1.0; reasons.append("MACD зростає вище нуля")
        elif macd.get("macd", 0) < 0 and not macd.get("hist_growing", True):
            score -= 1.0; reasons.append("MACD падає нижче нуля")

        # 3. Bollinger Bands (вага: 1.5)
        pct_b = bb.get("percent_b", 50)
        if pct_b < 5:
            score += 1.5; reasons.append("Ціна нижче нижньої BB (перепродана)")
        elif pct_b < 20:
            score += 0.75
        elif pct_b > 95:
            score -= 1.5; reasons.append("Ціна вище верхньої BB (перекуплена)")
        elif pct_b > 80:
            score -= 0.75
        if bb.get("squeeze"):
            reasons.append("BB Squeeze — очікується прорив ⚡")

        # 4. EMA Trend (вага: 2.0)
        tstrength = trend.get("strength", 0)
        if tstrength >= 4:
            score += 2.0; reasons.append("Сильний бичачий тренд (EMA)")
        elif tstrength >= 2:
            score += 1.0; reasons.append("Помірний бичачий тренд")
        elif tstrength <= -4:
            score -= 2.0; reasons.append("Сильний ведмежий тренд (EMA)")
        elif tstrength <= -2:
            score -= 1.0; reasons.append("Помірний ведмежий тренд")

        # 5. Volume (вага: 1.0)
        if volume.get("spike") and score > 0:
            score += 1.0; reasons.append("Сплеск обʼєму підтверджує зростання 🔥")
        elif volume.get("spike") and score < 0:
            score -= 1.0; reasons.append("Сплеск обʼєму підтверджує падіння 🔥")

        # 6. OBV (вага: 0.5)
        if obv.get("divergence"):
            reasons.append("OBV: дивергенція — можливий розворот ⚠️")
        elif obv.get("trend") == "bullish" and score > 0:
            score += 0.5
        elif obv.get("trend") == "bearish" and score < 0:
            score -= 0.5

        # 7. FUNDING RATE + OPEN INTEREST (вага: 2.0) 🆕
        #    Funding rate показує перекіс лонг/шорт позицій на ф'ючерсах.
        #    Екстремальний funding часто передує реверсії (overcrowded trade).
        #    Зростаюче OI + зростаюча ціна = підтвердження тренду капіталом.
        #    Зростаюче OI + ціна на місці = можливий "squeeze" попереду.
        funding = derivatives.get("funding_rate")
        oi_trend = derivatives.get("oi_trend")  # "rising" | "falling" | "flat"

        if funding is not None:
            funding_pct = funding * 100  # конвертуємо в %
            if funding_pct < -0.05:
                # Дуже негативний funding = шорти переплачують = можливий short squeeze (бичаче)
                score += 1.5; reasons.append(f"Funding={funding_pct:.3f}% сильно негативний — short squeeze risk 🟢")
            elif funding_pct < -0.02:
                score += 0.75; reasons.append(f"Funding={funding_pct:.3f}% негативний (шорти платять)")
            elif funding_pct > 0.08:
                # Дуже позитивний funding = лонги переплачують = перегрітий ринок (ведмеже)
                score -= 1.5; reasons.append(f"Funding={funding_pct:.3f}% екстремально високий — overheated longs 🔴")
            elif funding_pct > 0.04:
                score -= 0.75; reasons.append(f"Funding={funding_pct:.3f}% підвищений (лонги платять)")

        if oi_trend == "rising" and price_change > 1:
            score += 0.5; reasons.append("OI росте разом з ціною — капітал підтверджує тренд")
        elif oi_trend == "rising" and abs(price_change) < 0.5:
            reasons.append("OI росте, ціна на місці — можливий squeeze ⚡")
        elif oi_trend == "falling" and price_change > 1:
            reasons.append("OI спадає при зростанні ціни — слабкий тренд (закриття позицій) ⚠️")

        # 8. 24h price momentum (вага: 0.5)
        if price_change > 5:
            score += 0.5
        elif price_change < -5:
            score -= 0.5

        score = max(-10, min(10, score))

        # Determine direction and confidence from score
        if score >= 3.5:
            direction = "LONG"
            confidence = min(95, int(50 + score * 6))
        elif score <= -3.5:
            direction = "SHORT"
            confidence = min(95, int(50 + abs(score) * 6))
        else:
            direction = "NEUTRAL"
            confidence = max(20, int(50 - abs(score) * 5))

        # Confluence: how many indicators agree
        bullish_count = sum(1 for r in reasons if any(w in r for w in ["бичачий", "зростання", "перепрод", "🟢", "squeeze risk"]))
        bearish_count = sum(1 for r in reasons if any(w in r for w in ["ведмежий", "падіння", "перекуплен", "🔴", "overheated"]))

        return {
            "score": round(score, 2),
            "direction": direction,
            "confidence": confidence,
            "reasons": reasons,
            "bullish_signals": bullish_count,
            "bearish_signals": bearish_count,
        }

    # ─── Master calculate_all ─────────────────────────────────────────────────

    def calculate_all(self, klines: List[Dict], price: float, price_change: float = 0,
                       derivatives: Dict = None) -> Dict:
        if not klines:
            return {"rsi": 50.0, "macd_signal": "немає даних",
                    "bb_position": "немає даних", "volume": {}, "trend": {"label": "Немає даних"},
                    "signal_score": {"score": 0, "direction": "NEUTRAL", "confidence": 30}}

        closes = [k["close"] for k in klines]

        rsi      = self.calculate_rsi(closes)
        stoch    = self.calculate_stoch_rsi(closes)
        macd     = self.calculate_macd(closes)
        bb       = self.calculate_bollinger_bands(closes)
        atr      = self.calculate_atr(klines)
        obv      = self.calculate_obv(klines)
        volume   = self.analyze_volume(klines)
        sr       = self.calculate_support_resistance(klines, price)
        trend    = self.determine_trend(closes)
        scoring  = self.compute_signal_score(rsi, stoch, macd, bb, volume, trend, obv,
                                              price_change, derivatives)

        return {
            "rsi": rsi,
            "stoch_rsi": stoch,
            "macd": macd,
            "macd_signal": macd["interpretation"],
            "bollinger": bb,
            "bb_position": bb["position"],
            "atr": atr,
            "obv": obv,
            "volume": volume,
            "support_resistance": sr,
            "trend": trend,
            "signal_score": scoring,
            "closes": closes[-10:],
        }
