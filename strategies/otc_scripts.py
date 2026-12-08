import pandas as pd
from core import indicators as ta


def evaluate_otc_strategies(df: pd.DataFrame, expiry_candles: int = 1) -> list[dict]:
    """
    Evalúa 5 estrategias de alta selectividad (filtros estrictos de tendencia,
    extremos de volatilidad y confirmación de vela) sobre las velas reales.
    """
    close = df["Close"]
    open_p = df["Open"]
    high = df["High"]
    low = df["Low"]

    rsi4 = ta.rsi(close, length=4)
    rsi7 = ta.rsi(close, length=7)
    ema9 = ta.ema(close, length=9)
    ema21 = ta.ema(close, length=21)
    ema50 = ta.ema(close, length=50)
    bb = ta.bbands(close, length=20, std=2.2)
    bb_low = bb[[c for c in bb.columns if c.startswith("BBL_")][0]]
    bb_up = bb[[c for c in bb.columns if c.startswith("BBU_")][0]]
    stoch = ta.stoch(high, low, close, k=5, d=3)
    stoch_k = stoch.iloc[:, 0]
    macd_df = ta.macd(close)
    macd_hist = macd_df.iloc[:, 1]

    future_up = close.shift(-expiry_candles) > close
    future_down = close.shift(-expiry_candles) < close
    bull_candle = close > open_p
    bear_candle = close < open_p

    # 1. Francotirador RSI(4) + Bollinger Extremo (2.2) + Vela de Confirmación
    c1 = (low.shift(1) <= bb_low.shift(1)) & (rsi4.shift(1) <= 18) & bull_candle
    p1 = (high.shift(1) >= bb_up.shift(1)) & (rsi4.shift(1) >= 82) & bear_candle

    # 2. Pullback Tendencia Mayor (EMA 50) + Rebote en EMA 21
    c2 = (ema21 > ema50) & (low <= ema21) & (close > ema21) & (rsi7 < 48) & bull_candle
    p2 = (ema21 < ema50) & (high >= ema21) & (close < ema21) & (rsi7 > 52) & bear_candle

    # 3. Doble Filtro Estocástico Extremo (<15 / >85) + Banda Bollinger
    c3 = (stoch_k <= 15) & (close <= bb_low * 1.001) & (rsi7 <= 30)
    p3 = (stoch_k >= 85) & (close >= bb_up * 0.999) & (rsi7 >= 70)

    # 4. Impulso Limpio MACD + EMA 9/21
    c4 = (ema9 > ema21) & (ema21 > ema50) & (macd_hist > 0) & (macd_hist > macd_hist.shift(1)) & (rsi7.between(48, 64)) & bull_candle
    p4 = (ema9 < ema21) & (ema21 < ema50) & (macd_hist < 0) & (macd_hist < macd_hist.shift(1)) & (rsi7.between(36, 52)) & bear_candle

    # 5. Confluencia Maestra Atlas (4 Filtros)
    c5 = (close > ema50) & (rsi4 <= 22) & (stoch_k <= 20) & bull_candle
    p5 = (close < ema50) & (rsi4 >= 78) & (stoch_k >= 80) & bear_candle

    defs = [
        ("sniper_bb", "1. Francotirador RSI(4) + Bollinger 2.2", "Entra solo en extremos con vela de giro confirmada", c1, p1),
        ("pullback_ema", "2. Pullback Tendencia EMA 21/50", "Opera retrocesos limpios a favor de la tendencia mayor", c2, p2),
        ("stoch_extreme", "3. Estocástico Extremo + Banda", "Captura reversiones de alta probabilidad en pisos/techos", c3, p3),
        ("macd_impulse", "4. Impulso Limpio MACD + Triple EMA", "Sigue aceleración institucional con 3 EMAs alineadas", c4, p4),
        ("atlas_master", "5. Confluencia Maestra Atlas (4 Filtros)", "Máxima selectividad: tendencia + RSI + Estocástico + vela", c5, p5),
    ]

    results = []
    valid_idx = future_up.notna()
    for key, name, desc, calls, puts in defs:
        calls = calls.fillna(False) & valid_idx
        puts = puts.fillna(False) & valid_idx
        total = int(calls.sum() + puts.sum())
        wins = int((calls & future_up).sum() + (puts & future_down).sum())
        win_rate = (wins / total * 100.0) if total > 0 else 0.0
        results.append(
            {
                "key": key,
                "name": name,
                "desc": desc,
                "win_rate": win_rate,
                "wins": wins,
                "total": total,
                "rating": "Excelente" if win_rate >= 70 else ("Buena" if win_rate >= 58 else "Moderada"),
            }
        )

    results.sort(key=lambda r: (r["win_rate"], r["total"]), reverse=True)
    return results


def get_script_code(strategy_key: str, platform: str) -> str:
    """Devuelve el script listo para copiar en IQ Option (Lua) o TradingView (Pine v5)."""
    if platform == "IQ Option (Lua / QuadCode)":
        scripts = {
            "sniper_bb": """instrument { name = "Atlas - Francotirador RSI4 + BB 2.2", overlay = true }

rsi4 = rsi(close, 4)
upper, middle, lower = bollinger_bands(close, 20, 2.2)

call_sig = low[1] <= lower[1] and rsi4[1] <= 18 and close > open
put_sig  = high[1] >= upper[1] and rsi4[1] >= 82 and close < open

plot_shape(call_sig, "CALL", shape_style.triangleup, shape_size.large, "#22C55E", shape_location.belowbar)
plot_shape(put_sig, "PUT", shape_style.triangledown, shape_size.large, "#EF4444", shape_location.abovebar)""",
            "pullback_ema": """instrument { name = "Atlas - Pullback EMA 21/50", overlay = true }

e21 = ema(close, 21)
e50 = ema(close, 50)
rsi7 = rsi(close, 7)

plot(e21, "EMA 21", "#38BDF8")
plot(e50, "EMA 50", "#F59E0B")

call_sig = e21 > e50 and low <= e21 and close > e21 and rsi7 < 48 and close > open
put_sig  = e21 < e50 and high >= e21 and close < e21 and rsi7 > 52 and close < open

plot_shape(call_sig, "CALL", shape_style.triangleup, shape_size.large, "#22C55E", shape_location.belowbar)
plot_shape(put_sig, "PUT", shape_style.triangledown, shape_size.large, "#EF4444", shape_location.abovebar)""",
            "stoch_extreme": """instrument { name = "Atlas - Estocastico Extremo + BB", overlay = true }

rsi7 = rsi(close, 7)
k, d = stochastic(high, low, close, 5, 3)
upper, middle, lower = bollinger_bands(close, 20, 2.2)

call_sig = k <= 15 and close <= lower and rsi7 <= 30
put_sig  = k >= 85 and close >= upper and rsi7 >= 70

plot_shape(call_sig, "CALL", shape_style.triangleup, shape_size.large, "#22C55E", shape_location.belowbar)
plot_shape(put_sig, "PUT", shape_style.triangledown, shape_size.large, "#EF4444", shape_location.abovebar)""",
            "macd_impulse": """instrument { name = "Atlas - Impulso Triple EMA + MACD", overlay = true }

e9 = ema(close, 9)
e21 = ema(close, 21)
e50 = ema(close, 50)
rsi7 = rsi(close, 7)
macd_line, signal_line, hist = macd(close, 12, 26, 9)

call_sig = e9 > e21 and e21 > e50 and hist > 0 and hist > hist[1] and rsi7 >= 48 and rsi7 <= 64 and close > open
put_sig  = e9 < e21 and e21 < e50 and hist < 0 and hist < hist[1] and rsi7 >= 36 and rsi7 <= 52 and close < open

plot_shape(call_sig, "CALL", shape_style.triangleup, shape_size.large, "#22C55E", shape_location.belowbar)
plot_shape(put_sig, "PUT", shape_style.triangledown, shape_size.large, "#EF4444", shape_location.abovebar)""",
            "atlas_master": """instrument { name = "Atlas - Confluencia Maestra (4 Filtros)", overlay = true }

e50 = ema(close, 50)
rsi4 = rsi(close, 4)
k, d = stochastic(high, low, close, 5, 3)

call_sig = close > e50 and rsi4 <= 22 and k <= 20 and close > open
put_sig  = close < e50 and rsi4 >= 78 and k >= 80 and close < open

plot_shape(call_sig, "CALL", shape_style.triangleup, shape_size.large, "#22C55E", shape_location.belowbar)
plot_shape(put_sig, "PUT", shape_style.triangledown, shape_size.large, "#EF4444", shape_location.abovebar)""",
        }
        return scripts.get(strategy_key, scripts["sniper_bb"])

    pine = {
        "sniper_bb": """//@version=5
indicator("Atlas - Francotirador RSI(4) + BB 2.2", overlay=true)
rsi4 = ta.rsi(close, 4)
[mid, upper, lower] = ta.bb(close, 20, 2.2)
callSig = low[1] <= lower[1] and rsi4[1] <= 18 and close > open
putSig  = high[1] >= upper[1] and rsi4[1] >= 82 and close < open
plotshape(callSig, title="COMPRA", style=shape.triangleup, location=location.belowbar, color=color.green, size=size.small)
plotshape(putSig, title="VENTA", style=shape.triangledown, location=location.abovebar, color=color.red, size=size.small)""",
        "pullback_ema": """//@version=5
indicator("Atlas - Pullback EMA 21/50", overlay=true)
e21 = ta.ema(close, 21)
e50 = ta.ema(close, 50)
rsi7 = ta.rsi(close, 7)
plot(e21, color=color.aqua)
plot(e50, color=color.orange)
callSig = e21 > e50 and low <= e21 and close > e21 and rsi7 < 48 and close > open
putSig  = e21 < e50 and high >= e21 and close < e21 and rsi7 > 52 and close < open
plotshape(callSig, title="COMPRA", style=shape.triangleup, location=location.belowbar, color=color.green, size=size.small)
plotshape(putSig, title="VENTA", style=shape.triangledown, location=location.abovebar, color=color.red, size=size.small)""",
        "stoch_extreme": """//@version=5
indicator("Atlas - Estocastico Extremo + BB", overlay=true)
rsi7 = ta.rsi(close, 7)
k = ta.sma(ta.stoch(close, high, low, 5), 3)
[mid, upper, lower] = ta.bb(close, 20, 2.2)
callSig = k <= 15 and close <= lower and rsi7 <= 30
putSig  = k >= 85 and close >= upper and rsi7 >= 70
plotshape(callSig, title="COMPRA", style=shape.triangleup, location=location.belowbar, color=color.green, size=size.small)
plotshape(putSig, title="VENTA", style=shape.triangledown, location=location.abovebar, color=color.red, size=size.small)""",
        "macd_impulse": """//@version=5
indicator("Atlas - Impulso Triple EMA + MACD", overlay=true)
e9 = ta.ema(close, 9)
e21 = ta.ema(close, 21)
e50 = ta.ema(close, 50)
rsi7 = ta.rsi(close, 7)
[_, _, hist] = ta.macd(close, 12, 26, 9)
callSig = e9 > e21 and e21 > e50 and hist > 0 and hist > hist[1] and rsi7 >= 48 and rsi7 <= 64 and close > open
putSig  = e9 < e21 and e21 < e50 and hist < 0 and hist < hist[1] and rsi7 >= 36 and rsi7 <= 52 and close < open
plotshape(callSig, title="COMPRA", style=shape.triangleup, location=location.belowbar, color=color.green, size=size.small)
plotshape(putSig, title="VENTA", style=shape.triangledown, location=location.abovebar, color=color.red, size=size.small)""",
        "atlas_master": """//@version=5
indicator("Atlas - Confluencia Maestra (4 Filtros)", overlay=true)
e50 = ta.ema(close, 50)
rsi4 = ta.rsi(close, 4)
k = ta.sma(ta.stoch(close, high, low, 5), 3)
callSig = close > e50 and rsi4 <= 22 and k <= 20 and close > open
putSig  = close < e50 and rsi4 >= 78 and k >= 80 and close < open
plotshape(callSig, title="COMPRA", style=shape.triangleup, location=location.belowbar, color=color.green, size=size.small)
plotshape(putSig, title="VENTA", style=shape.triangledown, location=location.abovebar, color=color.red, size=size.small)""",
    }
    return pine.get(strategy_key, pine["sniper_bb"])
