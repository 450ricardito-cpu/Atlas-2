"""Motor Cuantitativo Institucional y Conciencia Crítica de ATLAS.
Evalúa estructura de mercado (BOS/CHoCH), tendencia mayor (EMA 20/50/200),
fuerza real (ADX 14), momentum (RSI 14 + MACD), volatilidad (ATR 14) y ratio R:R
para minimizar falsas señales y proteger el capital.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _compute_adx(df: pd.DataFrame, length: int = 14) -> float:
    try:
        high = df["High"].astype(float)
        low = df["Low"].astype(float)
        close = df["Close"].astype(float)
        up_move = high.diff()
        down_move = -low.diff()
        plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
        minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
        tr = pd.concat(
            [
                (high - low).abs(),
                (high - close.shift(1)).abs(),
                (low - close.shift(1)).abs(),
            ],
            axis=1,
        ).max(axis=1)
        atr = tr.rolling(length).mean().replace(0, np.nan)
        plus_di = 100.0 * pd.Series(plus_dm, index=df.index).rolling(length).mean() / atr
        minus_di = 100.0 * pd.Series(minus_dm, index=df.index).rolling(length).mean() / atr
        dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
        adx = dx.rolling(length).mean().dropna()
        return float(adx.iloc[-1]) if not adx.empty else 20.0
    except Exception:
        return 20.0


def institutional_trade_brain(
    df: pd.DataFrame,
    ticker: str,
    regime: dict,
    winner: pd.Series,
    rsi_now: float,
    ema20_now: float,
    ema50_now: float,
    macd_hist: float,
    atr_val: float,
    vol_ratio: float,
    first_name: str,
    next_window: str,
    is_welcome: bool = False,
) -> dict:
    """Evalúa confluencia multi-factor con filtro anti-error y genera diagnóstico humano."""
    last_price = float(df["Close"].iloc[-1])
    adx_val = _compute_adx(df, length=14)
    ema200_series = df["Close"].astype(float).ewm(span=min(200, len(df)), adjust=False).mean()
    ema200_now = float(ema200_series.iloc[-1])

    # Estructura reciente (últimas 10 velas vs 10 anteriores)
    hi_recent = float(df["High"].tail(10).max())
    hi_prev = float(df["High"].iloc[-20:-10].max()) if len(df) >= 20 else hi_recent
    lo_recent = float(df["Low"].tail(10).min())
    lo_prev = float(df["Low"].iloc[-20:-10].min()) if len(df) >= 20 else lo_recent

    bos_bull = last_price > hi_prev and lo_recent >= lo_prev * 0.997
    bos_bear = last_price < lo_prev and hi_recent <= hi_prev * 1.003

    bull_score = 0
    bear_score = 0

    # 1. Tendencia institucional
    if last_price > ema20_now > ema50_now:
        bull_score += 25
    elif last_price < ema20_now < ema50_now:
        bear_score += 25

    if last_price > ema200_now:
        bull_score += 15
    else:
        bear_score += 15

    # 2. Estructura (BOS)
    if bos_bull:
        bull_score += 20
    elif bos_bear:
        bear_score += 20

    # 3. Momentum (RSI + MACD)
    if 48 <= rsi_now <= 66 and macd_hist > 0:
        bull_score += 20
    elif 34 <= rsi_now <= 52 and macd_hist < 0:
        bear_score += 20

    # 4. Estrategia ganadora + volumen
    if bool(winner.get("last_entry", False)):
        bull_score += 12
    if bool(winner.get("last_exit", False)):
        bear_score += 12
    if vol_ratio >= 1.15:
        if bull_score > bear_score:
            bull_score += 8
        elif bear_score > bull_score:
            bear_score += 8

    asset_spoken = ticker.split(":")[0].replace("/USDT", "").replace("-USD", "").replace("=X", "").replace("=F", "")
    sl_dist = max(atr_val * 1.5, last_price * 0.004)
    tp_dist = sl_dist * 1.85  # Ratio R:R institucional >= 1:1.85

    # Filtro anti-error: mercado sin fuerza (ADX < 18) o sobrecompra/sobreventa extrema
    if rsi_now >= 74:
        decision = "ESPERAR"
        sig_cls = "sig-badge-sell"
        sig_txt = f"● SOBRECOMPRA EXTREMA ({ticker}) — No comprar arriba, esperar retroceso"
        sig_voice = "esperar retroceso por sobrecompra"
        buy_pct = 62
        human_msg = (
            f"Ojo {first_name}: aunque {asset_spoken} viene subiendo, el RSI ya alcanzó {rsi_now:.0f} puntos. "
            "Entrar en compra aquí arriba tiene alto riesgo de atraparte en un retroceso; es mejor esperar que respire hacia la EMA 20."
        )
    elif rsi_now <= 26:
        decision = "ESPERAR"
        sig_cls = "sig-badge-wait"
        sig_txt = f"● SOBREVENTA EXTREMA ({ticker}) — Vigilar rebote en {next_window}"
        sig_voice = "vigilar posible rebote en zona de sobreventa"
        buy_pct = 38
        human_msg = (
            f"{asset_spoken} cayó con fuerza y su RSI está en {rsi_now:.0f}. "
            "No persigas ventas en el piso; vigila si deja mecha de rechazo para un posible rebote técnico."
        )
    elif adx_val < 17.5 and max(bull_score, bear_score) < 75:
        decision = "ESPERAR"
        sig_cls = "sig-badge-wait"
        sig_txt = f"● NO HAY OPERACIÓN CLARA ({ticker}) — Rango lateral (ADX {adx_val:.1f})"
        sig_voice = "no hay operación clara, mercado lateral"
        buy_pct = 50
        human_msg = (
            f"Prefiero proteger tu capital en {asset_spoken}. La fuerza direccional está muy baja, con un ADX de {adx_val:.0f}, "
            "lo que indica un rango sucio donde las señales falsas abundan. Esperemos una ruptura limpia."
        )
    elif bull_score >= 65 and bull_score >= bear_score + 18:
        decision = "COMPRAR"
        sl_p = last_price - sl_dist
        tp_p = last_price + tp_dist
        sig_cls = "sig-badge-buy"
        sig_txt = f"● COMPRAR ({ticker}) — Ventana {next_window} | SL: ${sl_p:,.2f} | TP: ${tp_p:,.2f} (R:R 1:1.85)"
        sig_voice = f"comprar alrededor de las {next_window}"
        buy_pct = min(92, max(66, bull_score))
        human_msg = (
            f"Tenemos confluencia institucional alcista en {asset_spoken} con {bull_score} puntos de confirmación, "
            f"ADX en {adx_val:.0f} y la estrategia {winner['strategy']} respaldando el movimiento. "
            f"Te sugiero buscar compra alrededor de las {next_window}, con Stop en {sl_p:,.2f} y objetivo en {tp_p:,.2f}."
        )
    elif bear_score >= 65 and bear_score >= bull_score + 18:
        decision = "VENDER"
        sl_p = last_price + sl_dist
        tp_p = last_price - tp_dist
        sig_cls = "sig-badge-sell"
        sig_txt = f"● VENDER ({ticker}) — Ventana {next_window} | SL: ${sl_p:,.2f} | TP: ${tp_p:,.2f} (R:R 1:1.85)"
        sig_voice = f"vender alrededor de las {next_window}"
        buy_pct = max(8, min(34, 100 - bear_score))
        human_msg = (
            f"El flujo institucional en {asset_spoken} marca presión bajista clara con {bear_score} puntos de confluencia "
            f"y ruptura de estructura a la baja. "
            f"Te recomiendo vender o proteger capital cerca de las {next_window}, con Stop en {sl_p:,.2f} y toma de ganancia en {tp_p:,.2f}."
        )
    else:
        decision = "ESPERAR"
        sig_cls = "sig-badge-wait"
        sig_txt = f"● NO HAY OPERACIÓN VISIBLE ({ticker}) — Confluencia mixta ({bull_score} vs {bear_score})"
        sig_voice = "no hay operación visible, señales divididas"
        buy_pct = 50 + int((bull_score - bear_score) * 0.4)
        human_msg = (
            f"En {asset_spoken} los compradores y vendedores están divididos en este instante, "
            f"con el RSI en {rsi_now:.0f} y régimen {regime['regime_label']}. "
            "No hay margen seguro para arriesgar capital; mejor esperamos confirmación de la próxima vela."
        )

    if is_welcome:
        spoken_summary = f"Hola {first_name}, qué bueno verte en ATLAS. Ya tengo todos los mercados sincronizados. {human_msg}"
    else:
        spoken_summary = f"Hola {first_name}. {human_msg}"

    return {
        "decision": decision,
        "sig_cls": sig_cls,
        "sig_txt": sig_txt,
        "sig_voice": sig_voice,
        "buy_pct": max(5, min(95, int(buy_pct))),
        "adx": adx_val,
        "ema200": ema200_now,
        "bull_score": bull_score,
        "bear_score": bear_score,
        "spoken_summary": spoken_summary,
    }
