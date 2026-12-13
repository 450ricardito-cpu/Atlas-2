import numpy as np
import pandas as pd
from core import indicators as ta


def evaluate_otc_strategies(df: pd.DataFrame, expiry_candles: int = 1) -> list[dict]:
    """
    Evalúa 6 estrategias institucionales de alta selectividad para OTC:
    incluyen filtro de cuerpo real (anti-doji), fuerza ADX, ruptura de liquidez
    y confirmación de vela de giro para elevar la efectividad real.
    """
    close = df["Close"].astype(float)
    open_p = df["Open"].astype(float)
    high = df["High"].astype(float)
    low = df["Low"].astype(float)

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
    adx_df = ta.adx(high, low, close, length=14)
    adx = adx_df[[c for c in adx_df.columns if c.startswith("ADX_")][0]].fillna(18.0)

    rng = (high - low).replace(0, np.nan)
    body = (close - open_p).abs()
    body_ratio = (body / rng).fillna(0.0)
    lower_wick = (np.minimum(open_p, close) - low) / rng
    upper_wick = (high - np.maximum(open_p, close)) / rng

    # Filtro anti-doji y anti-agotamiento (no entrar tras 4 velas seguidas del mismo color)
    clean_body = body_ratio >= 0.30
    bull_candle = (close > open_p) & clean_body
    bear_candle = (close < open_p) & clean_body
    prev_4_bull = (close.shift(1) > open_p.shift(1)) & (close.shift(2) > open_p.shift(2)) & (close.shift(3) > open_p.shift(3)) & (close.shift(4) > open_p.shift(4))
    prev_4_bear = (close.shift(1) < open_p.shift(1)) & (close.shift(2) < open_p.shift(2)) & (close.shift(3) < open_p.shift(3)) & (close.shift(4) < open_p.shift(4))

    future_up = close.shift(-expiry_candles) > close
    future_down = close.shift(-expiry_candles) < close

    # 1. Francotirador RSI(4) + Bollinger Extremo (2.2) + Vela de Confirmación
    c1 = (low.shift(1) <= bb_low.shift(1)) & (rsi4.shift(1) <= 18) & bull_candle & (lower_wick.shift(1) >= 0.25)
    p1 = (high.shift(1) >= bb_up.shift(1)) & (rsi4.shift(1) >= 82) & bear_candle & (upper_wick.shift(1) >= 0.25)

    # 2. Pullback Tendencia Mayor (EMA 50) + Rebote en EMA 21 + ADX
    c2 = (ema21 > ema50) & (low <= ema21) & (close > ema21) & (rsi7 < 48) & (adx >= 17) & bull_candle & (~prev_4_bull)
    p2 = (ema21 < ema50) & (high >= ema21) & (close < ema21) & (rsi7 > 52) & (adx >= 17) & bear_candle & (~prev_4_bear)

    # 3. Doble Filtro Estocástico Extremo (<15 / >85) + Banda Bollinger + Rechazo
    c3 = (stoch_k <= 15) & (close <= bb_low * 1.001) & (rsi7 <= 30) & (lower_wick >= 0.28)
    p3 = (stoch_k >= 85) & (close >= bb_up * 0.999) & (rsi7 >= 70) & (upper_wick >= 0.28)

    # 4. Impulso Limpio MACD + Triple EMA + Anti-Agotamiento
    c4 = (ema9 > ema21) & (ema21 > ema50) & (macd_hist > 0) & (macd_hist > macd_hist.shift(1)) & (rsi7.between(46, 63)) & (adx >= 19) & bull_candle & (~prev_4_bull)
    p4 = (ema9 < ema21) & (ema21 < ema50) & (macd_hist < 0) & (macd_hist < macd_hist.shift(1)) & (rsi7.between(37, 54)) & (adx >= 19) & bear_candle & (~prev_4_bear)

    # 5. Confluencia Maestra Atlas (4 Filtros + Anti-Doji)
    c5 = (close > ema50) & (rsi4 <= 22) & (stoch_k <= 20) & bull_candle
    p5 = (close < ema50) & (rsi4 >= 78) & (stoch_k >= 80) & bear_candle

    # 6. Barrida de Liquidez + Vela de Rechazo (Smart Money OTC)
    prev_lo = low.rolling(10).min().shift(1)
    prev_hi = high.rolling(10).max().shift(1)
    c6 = (low < prev_lo) & (close > prev_lo) & (lower_wick >= 0.38) & (rsi7 <= 42)
    p6 = (high > prev_hi) & (close < prev_hi) & (upper_wick >= 0.38) & (rsi7 >= 58)

    # 7. Patrón 1-2 Pullback + Continuación Limpia (1 impulso fuerte + 1 retroceso débil + giro)
    big_bull_2 = (close.shift(2) > open_p.shift(2)) & (body.shift(2) > body.rolling(10).mean().shift(2) * 1.15)
    weak_red_1 = (close.shift(1) < open_p.shift(1)) & (body.shift(1) < body.shift(2) * 0.65)
    c7 = big_bull_2 & weak_red_1 & bull_candle & (close > ema21) & (adx >= 16)
    big_bear_2 = (close.shift(2) < open_p.shift(2)) & (body.shift(2) > body.rolling(10).mean().shift(2) * 1.15)
    weak_green_1 = (close.shift(1) > open_p.shift(1)) & (body.shift(1) < body.shift(2) * 0.65)
    p7 = big_bear_2 & weak_green_1 & bear_candle & (close < ema21) & (adx >= 16)

    # 8. Divergencia RSI(7) + Rechazo en Banda Extrema
    c8 = (low <= low.rolling(8).min().shift(1)) & (rsi7 > rsi7.shift(4) + 3.0) & (rsi7 <= 44) & (lower_wick >= 0.30)
    p8 = (high >= high.rolling(8).max().shift(1)) & (rsi7 < rsi7.shift(4) - 3.0) & (rsi7 >= 56) & (upper_wick >= 0.30)

    defs = [
        ("liquidity_sweep", "1. Barrida de Liquidez + Rechazo (Smart Money)", "Captura trampas en pisos/techos de 10 velas con mecha institucional", c6, p6),
        ("pullback_12", "7. Patrón 1-2 Pullback + Continuación Limpia", "Impulso fuerte + retroceso débil + vela limpia a favor de EMA 21", c7, p7),
        ("rsi_div_extremo", "8. Divergencia RSI(7) + Rechazo en Extremo", "Detecta agotamiento real cuando el precio barre extremo sin fuerza RSI", c8, p8),
        ("sniper_bb", "2. Francotirador RSI(4) + Bollinger 2.2", "Entra solo en extremos con mecha previa y vela de giro confirmada", c1, p1),
        ("pullback_ema", "3. Pullback Tendencia EMA 21/50 + ADX", "Opera retrocesos limpios con fuerza ADX >= 17 y sin agotamiento", c2, p2),
        ("stoch_extreme", "4. Estocástico Extremo + Banda + Mecha", "Captura reversiones de alta probabilidad en pisos/techos", c3, p3),
        ("macd_impulse", "5. Impulso Limpio MACD + Triple EMA + ADX", "Sigue aceleración institucional con 3 EMAs alineadas y anti-agotamiento", c4, p4),
        ("atlas_master", "6. Confluencia Maestra Atlas (4 Filtros)", "Máxima selectividad: tendencia + RSI + Estocástico + cuerpo limpio", c5, p5),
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
            "liquidity_sweep": """instrument { name = "Atlas - Barrida de Liquidez + Rechazo", overlay = true }

rsi7 = rsi(close, 7)
prev_lo = lowest(low[1], 10)
prev_hi = highest(high[1], 10)
rng = max(high - low, 0.00001)
l_wick = (min(open, close) - low) / rng
u_wick = (high - max(open, close)) / rng

call_sig = low < prev_lo and close > prev_lo and l_wick >= 0.38 and rsi7 <= 42
put_sig  = high > prev_hi and close < prev_hi and u_wick >= 0.38 and rsi7 >= 58

plot_shape(call_sig, "CALL", shape_style.triangleup, shape_size.large, "#22C55E", shape_location.belowbar)
plot_shape(put_sig, "PUT", shape_style.triangledown, shape_size.large, "#EF4444", shape_location.abovebar)""",
            "sniper_bb": """instrument { name = "Atlas - Francotirador RSI4 + BB 2.2", overlay = true }

rsi4 = rsi(close, 4)
upper, middle, lower = bollinger_bands(close, 20, 2.2)
rng = max(high - low, 0.00001)
clean_body = abs(close - open) / rng >= 0.30

call_sig = low[1] <= lower[1] and rsi4[1] <= 18 and close > open and clean_body
put_sig  = high[1] >= upper[1] and rsi4[1] >= 82 and close < open and clean_body

plot_shape(call_sig, "CALL", shape_style.triangleup, shape_size.large, "#22C55E", shape_location.belowbar)
plot_shape(put_sig, "PUT", shape_style.triangledown, shape_size.large, "#EF4444", shape_location.abovebar)""",
            "pullback_ema": """instrument { name = "Atlas - Pullback EMA 21/50 + Anti-Doji", overlay = true }

e21 = ema(close, 21)
e50 = ema(close, 50)
rsi7 = rsi(close, 7)
rng = max(high - low, 0.00001)
clean_body = abs(close - open) / rng >= 0.30

plot(e21, "EMA 21", "#38BDF8")
plot(e50, "EMA 50", "#F59E0B")

call_sig = e21 > e50 and low <= e21 and close > e21 and rsi7 < 48 and close > open and clean_body
put_sig  = e21 < e50 and high >= e21 and close < e21 and rsi7 > 52 and close < open and clean_body

plot_shape(call_sig, "CALL", shape_style.triangleup, shape_size.large, "#22C55E", shape_location.belowbar)
plot_shape(put_sig, "PUT", shape_style.triangledown, shape_size.large, "#EF4444", shape_location.abovebar)""",
            "stoch_extreme": """instrument { name = "Atlas - Estocastico Extremo + BB + Rechazo", overlay = true }

rsi7 = rsi(close, 7)
k, d = stochastic(high, low, close, 5, 3)
upper, middle, lower = bollinger_bands(close, 20, 2.2)
rng = max(high - low, 0.00001)
l_wick = (min(open, close) - low) / rng
u_wick = (high - max(open, close)) / rng

call_sig = k <= 15 and close <= lower and rsi7 <= 30 and l_wick >= 0.28
put_sig  = k >= 85 and close >= upper and rsi7 >= 70 and u_wick >= 0.28

plot_shape(call_sig, "CALL", shape_style.triangleup, shape_size.large, "#22C55E", shape_location.belowbar)
plot_shape(put_sig, "PUT", shape_style.triangledown, shape_size.large, "#EF4444", shape_location.abovebar)""",
            "macd_impulse": """instrument { name = "Atlas - Impulso Triple EMA + MACD", overlay = true }

e9 = ema(close, 9)
e21 = ema(close, 21)
e50 = ema(close, 50)
rsi7 = rsi(close, 7)
macd_line, signal_line, hist = macd(close, 12, 26, 9)
rng = max(high - low, 0.00001)
clean_body = abs(close - open) / rng >= 0.30

call_sig = e9 > e21 and e21 > e50 and hist > 0 and hist > hist[1] and rsi7 >= 46 and rsi7 <= 63 and close > open and clean_body
put_sig  = e9 < e21 and e21 < e50 and hist < 0 and hist < hist[1] and rsi7 >= 37 and rsi7 <= 54 and close < open and clean_body

plot_shape(call_sig, "CALL", shape_style.triangleup, shape_size.large, "#22C55E", shape_location.belowbar)
plot_shape(put_sig, "PUT", shape_style.triangledown, shape_size.large, "#EF4444", shape_location.abovebar)""",
            "atlas_master": """instrument { name = "Atlas - Confluencia Maestra (4 Filtros)", overlay = true }

e50 = ema(close, 50)
rsi4 = rsi(close, 4)
k, d = stochastic(high, low, close, 5, 3)
rng = max(high - low, 0.00001)
clean_body = abs(close - open) / rng >= 0.30

call_sig = close > e50 and rsi4 <= 22 and k <= 20 and close > open and clean_body
put_sig  = close < e50 and rsi4 >= 78 and k >= 80 and close < open and clean_body

plot_shape(call_sig, "CALL", shape_style.triangleup, shape_size.large, "#22C55E", shape_location.belowbar)
plot_shape(put_sig, "PUT", shape_style.triangledown, shape_size.large, "#EF4444", shape_location.abovebar)""",
            "pullback_12": """instrument { name = "Atlas - Patron 1-2 Pullback Limpio", overlay = true }

e21 = ema(close, 21)
b0 = abs(close - open)
b1 = abs(close[1] - open[1])
b2 = abs(close[2] - open[2])

call_sig = close[2] > open[2] and close[1] < open[1] and b1 < b2 * 0.65 and close > open and close > e21
put_sig  = close[2] < open[2] and close[1] > open[1] and b1 < b2 * 0.65 and close < open and close < e21

plot_shape(call_sig, "CALL", shape_style.triangleup, shape_size.large, "#22C55E", shape_location.belowbar)
plot_shape(put_sig, "PUT", shape_style.triangledown, shape_size.large, "#EF4444", shape_location.abovebar)""",
            "rsi_div_extremo": """instrument { name = "Atlas - Divergencia RSI7 + Rechazo", overlay = true }

rsi7 = rsi(close, 7)
rng = max(high - low, 0.00001)
l_wick = (min(open, close) - low) / rng
u_wick = (high - max(open, close)) / rng

call_sig = low <= lowest(low[1], 8) and rsi7 > rsi7[4] + 3 and rsi7 <= 44 and l_wick >= 0.30
put_sig  = high >= highest(high[1], 8) and rsi7 < rsi7[4] - 3 and rsi7 >= 56 and u_wick >= 0.30

plot_shape(call_sig, "CALL", shape_style.triangleup, shape_size.large, "#22C55E", shape_location.belowbar)
plot_shape(put_sig, "PUT", shape_style.triangledown, shape_size.large, "#EF4444", shape_location.abovebar)""",
        }
        return scripts.get(strategy_key, scripts["liquidity_sweep"])

    pine = {
        "liquidity_sweep": """//@version=5
indicator("Atlas - Barrida de Liquidez + Rechazo", overlay=true)
rsi7 = ta.rsi(close, 7)
prevLo = ta.lowest(low[1], 10)
prevHi = ta.highest(high[1], 10)
rng = math.max(high - low, 0.00001)
lWick = (math.min(open, close) - low) / rng
uWick = (high - math.max(open, close)) / rng
callSig = low < prevLo and close > prevLo and lWick >= 0.38 and rsi7 <= 42
putSig  = high > prevHi and close < prevHi and uWick >= 0.38 and rsi7 >= 58
plotshape(callSig, title="COMPRA", style=shape.triangleup, location=location.belowbar, color=color.green, size=size.small)
plotshape(putSig, title="VENTA", style=shape.triangledown, location=location.abovebar, color=color.red, size=size.small)""",
        "sniper_bb": """//@version=5
indicator("Atlas - Francotirador RSI(4) + BB 2.2", overlay=true)
rsi4 = ta.rsi(close, 4)
[mid, upper, lower] = ta.bb(close, 20, 2.2)
cleanBody = math.abs(close - open) / math.max(high - low, 0.00001) >= 0.30
callSig = low[1] <= lower[1] and rsi4[1] <= 18 and close > open and cleanBody
putSig  = high[1] >= upper[1] and rsi4[1] >= 82 and close < open and cleanBody
plotshape(callSig, title="COMPRA", style=shape.triangleup, location=location.belowbar, color=color.green, size=size.small)
plotshape(putSig, title="VENTA", style=shape.triangledown, location=location.abovebar, color=color.red, size=size.small)""",
        "pullback_ema": """//@version=5
indicator("Atlas - Pullback EMA 21/50 + Anti-Doji", overlay=true)
e21 = ta.ema(close, 21)
e50 = ta.ema(close, 50)
rsi7 = ta.rsi(close, 7)
cleanBody = math.abs(close - open) / math.max(high - low, 0.00001) >= 0.30
plot(e21, color=color.aqua)
plot(e50, color=color.orange)
callSig = e21 > e50 and low <= e21 and close > e21 and rsi7 < 48 and close > open and cleanBody
putSig  = e21 < e50 and high >= e21 and close < e21 and rsi7 > 52 and close < open and cleanBody
plotshape(callSig, title="COMPRA", style=shape.triangleup, location=location.belowbar, color=color.green, size=size.small)
plotshape(putSig, title="VENTA", style=shape.triangledown, location=location.abovebar, color=color.red, size=size.small)""",
        "stoch_extreme": """//@version=5
indicator("Atlas - Estocastico Extremo + BB + Rechazo", overlay=true)
rsi7 = ta.rsi(close, 7)
k = ta.sma(ta.stoch(close, high, low, 5), 3)
[mid, upper, lower] = ta.bb(close, 20, 2.2)
rng = math.max(high - low, 0.00001)
lWick = (math.min(open, close) - low) / rng
uWick = (high - math.max(open, close)) / rng
callSig = k <= 15 and close <= lower and rsi7 <= 30 and lWick >= 0.28
putSig  = k >= 85 and close >= upper and rsi7 >= 70 and uWick >= 0.28
plotshape(callSig, title="COMPRA", style=shape.triangleup, location=location.belowbar, color=color.green, size=size.small)
plotshape(putSig, title="VENTA", style=shape.triangledown, location=location.abovebar, color=color.red, size=size.small)""",
        "macd_impulse": """//@version=5
indicator("Atlas - Impulso Triple EMA + MACD", overlay=true)
e9 = ta.ema(close, 9)
e21 = ta.ema(close, 21)
e50 = ta.ema(close, 50)
rsi7 = ta.rsi(close, 7)
[_, _, hist] = ta.macd(close, 12, 26, 9)
cleanBody = math.abs(close - open) / math.max(high - low, 0.00001) >= 0.30
callSig = e9 > e21 and e21 > e50 and hist > 0 and hist > hist[1] and rsi7 >= 46 and rsi7 <= 63 and close > open and cleanBody
putSig  = e9 < e21 and e21 < e50 and hist < 0 and hist < hist[1] and rsi7 >= 37 and rsi7 <= 54 and close < open and cleanBody
plotshape(callSig, title="COMPRA", style=shape.triangleup, location=location.belowbar, color=color.green, size=size.small)
plotshape(putSig, title="VENTA", style=shape.triangledown, location=location.abovebar, color=color.red, size=size.small)""",
        "atlas_master": """//@version=5
indicator("Atlas - Confluencia Maestra (4 Filtros)", overlay=true)
e50 = ta.ema(close, 50)
rsi4 = ta.rsi(close, 4)
k = ta.sma(ta.stoch(close, high, low, 5), 3)
cleanBody = math.abs(close - open) / math.max(high - low, 0.00001) >= 0.30
callSig = close > e50 and rsi4 <= 22 and k <= 20 and close > open and cleanBody
putSig  = close < e50 and rsi4 >= 78 and k >= 80 and close < open and cleanBody
plotshape(callSig, title="COMPRA", style=shape.triangleup, location=location.belowbar, color=color.green, size=size.small)
plotshape(putSig, title="VENTA", style=shape.triangledown, location=location.abovebar, color=color.red, size=size.small)""",
        "pullback_12": """//@version=5
indicator("Atlas - Patron 1-2 Pullback Limpio", overlay=true)
e21 = ta.ema(close, 21)
b1 = math.abs(close[1] - open[1])
b2 = math.abs(close[2] - open[2])
callSig = close[2] > open[2] and close[1] < open[1] and b1 < b2 * 0.65 and close > open and close > e21
putSig  = close[2] < open[2] and close[1] > open[1] and b1 < b2 * 0.65 and close < open and close < e21
plotshape(callSig, title="COMPRA", style=shape.triangleup, location=location.belowbar, color=color.green, size=size.small)
plotshape(putSig, title="VENTA", style=shape.triangledown, location=location.abovebar, color=color.red, size=size.small)""",
        "rsi_div_extremo": """//@version=5
indicator("Atlas - Divergencia RSI7 + Rechazo", overlay=true)
rsi7 = ta.rsi(close, 7)
rng = math.max(high - low, 0.00001)
lWick = (math.min(open, close) - low) / rng
uWick = (high - math.max(open, close)) / rng
callSig = low <= ta.lowest(low[1], 8) and rsi7 > rsi7[4] + 3 and rsi7 <= 44 and lWick >= 0.30
putSig  = high >= ta.highest(high[1], 8) and rsi7 < rsi7[4] - 3 and rsi7 >= 56 and uWick >= 0.30
plotshape(callSig, title="COMPRA", style=shape.triangleup, location=location.belowbar, color=color.green, size=size.small)
plotshape(putSig, title="VENTA", style=shape.triangledown, location=location.abovebar, color=color.red, size=size.small)""",
    }
    return pine.get(strategy_key, pine["liquidity_sweep"])
