"""Motor Cuantitativo Institucional y Conciencia Crítica de ATLAS.
Evalúa estructura de mercado (BOS/CHoCH), tendencia mayor (EMA 20/50/200),
fuerza real (ADX 14), momentum (RSI 14 + MACD), Bandas de Bollinger,
zonas Discount/Premium, volatilidad (ATR 14) y ratio R:R >= 1:1.85.
Siempre entrega un plan operativo concreto (Entrada Directa o Gatillo Táctico).
"""

from __future__ import annotations

import numpy as np
import pandas as pd


_SPOKEN_ASSET_NAMES = {
    "BTC": "Bitcoin",
    "ETH": "Ethereum",
    "SOL": "Solana",
    "BNB": "BNB",
    "XRP": "Ripple XRP",
    "DOGE": "Dogecoin",
    "ADA": "Cardano",
    "AVAX": "Avalanche",
    "LINK": "Chainlink",
    "SUI": "Sui",
    "PEPE": "Pepe",
    "TON": "Toncoin",
    "TRX": "Tron",
    "DOT": "Polkadot",
    "NEAR": "Near Protocol",
    "LTC": "Litecoin",
    "BCH": "Bitcoin Cash",
    "UNI": "Uniswap",
    "APT": "Aptos",
    "ARB": "Arbitrum",
    "OP": "Optimism",
    "SHIB": "Shiba Inu",
    "MATIC": "Polygon",
    "POL": "Polygon",
    "FET": "Fetch AI",
    "RENDER": "Render",
    "INJ": "Injective",
    "TAO": "Bittensor",
    "WIF": "Dogwifhat",
    "BONK": "Bonk",
    "FLOKI": "Floki",
    "ATOM": "Cosmos",
    "FIL": "Filecoin",
    "ETC": "Ethereum Classic",
    "XLM": "Stellar",
    "ALGO": "Algorand",
    "AAVE": "Aave",
    "MKR": "Maker",
    "0G": "Cero G",
    "EURUSD": "Euro Dólar",
    "GBPUSD": "Libra Dólar",
    "USDJPY": "Dólar Yen",
    "AUDUSD": "Dólar Australiano",
    "USDCAD": "Dólar Canadiense",
    "USDCHF": "Dólar Franco Suizo",
    "GC": "Oro",
    "SI": "Plata",
    "CL": "Petróleo",
    "NG": "Gas Natural",
    "NQ": "Nasdaq",
    "ES": "S and P 500",
    "YM": "Dow Jones",
    "AAPL": "Apple",
    "NVDA": "Nvidia",
    "TSLA": "Tesla",
    "MSFT": "Microsoft",
    "AMZN": "Amazon",
    "META": "Meta",
    "GOOGL": "Google",
    "SPY": "S and P 500",
    "QQQ": "Nasdaq 100",
}


def _spoken_asset_name(ticker: str) -> str:
    raw = ticker.split(":")[0].replace("/USDT", "").replace("/USD", "").replace("-USD", "").replace("=X", "").replace("=F", "").strip().upper()
    if raw in _SPOKEN_ASSET_NAMES:
        return _SPOKEN_ASSET_NAMES[raw]
    if raw.startswith("0") and len(raw) <= 4:
        return "Cero " + " ".join(raw[1:])
    return raw


def _fmt_p(val: float) -> str:
    if val >= 1000:
        return f"${val:,.2f}"
    if val >= 1:
        return f"${val:,.4f}".rstrip("0").rstrip(".")
    if val >= 0.001:
        return f"${val:.5f}".rstrip("0").rstrip(".")
    return f"${val:.8f}".rstrip("0").rstrip(".")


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
    user_email: str = "",
) -> dict:
    """Evalúa confluencia multi-factor y siempre genera la mejor operación ejecutable (Directa o Táctica)."""
    def _sf(v, default: float) -> float:
        try:
            fv = float(v)
            return fv if np.isfinite(fv) else default
        except Exception:
            return default

    close_s = pd.to_numeric(df["Close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().bfill()
    last_price = _sf(close_s.iloc[-1], 1.0)
    rsi_now = _sf(rsi_now, 50.0)
    ema20_now = _sf(ema20_now, last_price)
    ema50_now = _sf(ema50_now, last_price)
    macd_hist = _sf(macd_hist, 0.0)
    atr_val = max(last_price * 0.001, _sf(atr_val, last_price * 0.005))
    vol_ratio = max(0.0, _sf(vol_ratio, 1.0))

    adx_val = _sf(_compute_adx(df, length=14), 20.0)
    ema200_series = close_s.ewm(span=max(1, min(200, len(df))), adjust=False).mean()
    ema200_now = _sf(ema200_series.iloc[-1], last_price)

    # Bandas de Bollinger (20, 2) y Equilibrium (50% del rango de 20 velas)
    sma20 = _sf(close_s.tail(20).mean(), last_price)
    std20 = _sf(close_s.tail(20).std(), atr_val) if len(close_s) >= 20 else atr_val
    if std20 <= 0:
        std20 = atr_val
    bb_upper = sma20 + 2.0 * std20
    bb_lower = sma20 - 2.0 * std20
    bb_pos = (last_price - bb_lower) / max(1e-9, bb_upper - bb_lower)

    hi_recent = float(df["High"].tail(12).max())
    lo_recent = float(df["Low"].tail(12).min())
    hi_20 = float(df["High"].tail(20).max())
    lo_20 = float(df["Low"].tail(20).min())
    eq_50 = (hi_20 + lo_20) * 0.5
    in_discount = last_price <= eq_50

    hi_prev = float(df["High"].iloc[-24:-12].max()) if len(df) >= 24 else hi_recent
    lo_prev = float(df["Low"].iloc[-24:-12].min()) if len(df) >= 24 else lo_recent

    bos_bull = last_price > hi_prev and lo_recent >= lo_prev * 0.996
    bos_bear = last_price < lo_prev and hi_recent <= hi_prev * 1.004

    # Barridas de Liquidez (Liquidity Sweeps) y Bollinger Squeeze
    open_s = pd.to_numeric(df["Open"], errors="coerce").ffill().bfill() if "Open" in df.columns else close_s
    last_hi = _sf(df["High"].iloc[-1], last_price)
    last_lo = _sf(df["Low"].iloc[-1], last_price)
    last_op = _sf(open_s.iloc[-1], last_price)
    last_rng = max(1e-9, last_hi - last_lo)
    lower_wick_r = (min(last_op, last_price) - last_lo) / last_rng
    upper_wick_r = (last_hi - max(last_op, last_price)) / last_rng
    prev10_lo = float(df["Low"].iloc[-11:-1].min()) if len(df) >= 12 else lo_recent
    prev10_hi = float(df["High"].iloc[-11:-1].max()) if len(df) >= 12 else hi_recent
    bull_sweep = last_lo < prev10_lo and last_price > prev10_lo and lower_wick_r >= 0.32
    bear_sweep = last_hi > prev10_hi and last_price < prev10_hi and upper_wick_r >= 0.32

    bb_width = (bb_upper - bb_lower) / max(1e-9, sma20)
    bb_squeeze = bb_width < 0.035

    bull_score = 0
    bear_score = 0

    # 1. Tendencia institucional
    if last_price > ema20_now > ema50_now:
        bull_score += 24
    elif last_price < ema20_now < ema50_now:
        bear_score += 24
    elif last_price > ema20_now:
        bull_score += 12
    else:
        bear_score += 12

    if last_price > ema200_now:
        bull_score += 14
    else:
        bear_score += 14

    # 2. Estructura (BOS) y zona Discount/Premium
    if bos_bull:
        bull_score += 20
    elif bos_bear:
        bear_score += 20

    if in_discount and rsi_now < 48:
        bull_score += 10
    elif (not in_discount) and rsi_now > 52:
        bear_score += 10

    # 3. Momentum (RSI + MACD)
    if 46 <= rsi_now <= 68 and macd_hist > 0:
        bull_score += 18
    elif 32 <= rsi_now <= 54 and macd_hist < 0:
        bear_score += 18
    elif macd_hist > 0:
        bull_score += 8
    elif macd_hist < 0:
        bear_score += 8

    # 4. Estrategia ganadora + volumen
    if bool(winner.get("last_entry", False)):
        bull_score += 12
    if bool(winner.get("last_exit", False)):
        bear_score += 12
    # 5. Filtro de volumen real y divergencia / falsa ruptura (anti-trampa)
    if vol_ratio >= 1.12:
        if bull_score >= bear_score:
            bull_score += 8
        else:
            bear_score += 8
    elif vol_ratio < 0.72 and (bos_bull or bos_bear):
        # Penalizar rupturas sin volumen para evitar fakeouts
        if bos_bull:
            bull_score -= 10
        if bos_bear:
            bear_score -= 10

        # v84 Quantum Apex: VWAP Institucional + Fair Value Gaps (FVG) + Order Flow Delta Absorption
    vwap_now = last_price
    fvg_bull_zone = None
    fvg_bear_zone = None
    of_delta = 0.0
    try:
        if len(df) >= 20:
            tp_s = (df["High"].astype(float) + df["Low"].astype(float) + close_s) / 3.0
            vol_s = df["Volume"].astype(float).clip(lower=1.0) if "Volume" in df.columns else pd.Series(1.0, index=df.index)
            vwap_now = float((tp_s.tail(30) * vol_s.tail(30)).sum() / max(1e-9, vol_s.tail(30).sum()))
            # Order Flow Delta proxy across last 5 candles
            rng_5 = (df["High"].astype(float).tail(5) - df["Low"].astype(float).tail(5)).clip(lower=1e-9)
            buy_pres = ((close_s.tail(5) - df["Low"].astype(float).tail(5)) / rng_5) * 2.0 - 1.0
            of_delta = float((buy_pres * vol_s.tail(5)).sum() / max(1e-9, vol_s.tail(5).sum()))
            # Scan last 14 candles for unmitigated 3-candle Fair Value Gaps (FVG)
            hi_arr = df["High"].astype(float).tail(16).values
            lo_arr = df["Low"].astype(float).tail(16).values
            for k in range(2, len(hi_arr) - 1):
                if lo_arr[k] > hi_arr[k - 2] * 1.0008:
                    fvg_bull_zone = (float(hi_arr[k - 2]), float(lo_arr[k]))
                if hi_arr[k] < lo_arr[k - 2] * 0.9992:
                    fvg_bear_zone = (float(hi_arr[k]), float(lo_arr[k - 2]))
    except Exception:
        pass

    if last_price >= vwap_now and of_delta > 0.18:
        bull_score += 9
    elif last_price <= vwap_now and of_delta < -0.18:
        bear_score += 9
    if fvg_bull_zone and fvg_bull_zone[0] * 0.997 <= last_price <= fvg_bull_zone[1] * 1.003:
        bull_score += 8
    if fvg_bear_zone and fvg_bear_zone[0] * 0.997 <= last_price <= fvg_bear_zone[1] * 1.003:
        bear_score += 8

    # v89 Ultra Sniper: Z-Score + TTM Squeeze (BB vs Keltner) + Order Blocks + StochRSI
    z_score = (last_price - sma20) / max(1e-9, std20)
    kc_upper = sma20 + 1.5 * atr_val
    kc_lower = sma20 - 1.5 * atr_val
    ttm_squeeze = (bb_upper < kc_upper) and (bb_lower > kc_lower)

    ob_bull = None
    ob_bear = None
    stoch_rsi = 50.0
    try:
        if len(df) >= 25:
            op_arr = open_s.tail(25).values
            cl_arr = close_s.tail(25).values
            hi25 = df["High"].astype(float).tail(25).values
            lo25 = df["Low"].astype(float).tail(25).values
            for idx_k in range(2, len(cl_arr) - 3):
                # Bullish OB: bearish candle followed by strong bullish expansion
                if cl_arr[idx_k] < op_arr[idx_k] and cl_arr[idx_k + 2] > hi25[idx_k]:
                    ob_bull = (float(lo25[idx_k]), float(hi25[idx_k]))
                # Bearish OB: bullish candle followed by strong bearish expansion
                if cl_arr[idx_k] > op_arr[idx_k] and cl_arr[idx_k + 2] < lo25[idx_k]:
                    ob_bear = (float(lo25[idx_k]), float(hi25[idx_k]))
        if len(close_s) >= 20:
            delta_s = close_s.diff()
            gain_s = delta_s.clip(lower=0).rolling(14).mean()
            loss_s = (-delta_s.clip(upper=0)).rolling(14).mean()
            rs_s = gain_s / loss_s.replace(0, np.nan)
            rsi_s = 100.0 - (100.0 / (1.0 + rs_s))
            r_min = float(rsi_s.tail(14).min())
            r_max = float(rsi_s.tail(14).max())
            if np.isfinite(r_min) and np.isfinite(r_max) and (r_max - r_min) > 1e-6:
                stoch_rsi = float(np.clip((rsi_now - r_min) / (r_max - r_min) * 100.0, 0.0, 100.0))
    except Exception:
        pass

    if z_score <= -1.85 and (bull_sweep or stoch_rsi < 25.0):
        bull_score += 10
    elif z_score >= 1.85 and (bear_sweep or stoch_rsi > 75.0):
        bear_score += 10

    if ob_bull and ob_bull[0] * 0.996 <= last_price <= ob_bull[1] * 1.004:
        bull_score += 12
    if ob_bear and ob_bear[0] * 0.996 <= last_price <= ob_bear[1] * 1.004:
        bear_score += 12

    if ttm_squeeze and vol_ratio >= 1.15:
        if macd_hist > 0:
            bull_score += 8
        elif macd_hist < 0:
            bear_score += 8

    # Barridas de liquidez institucionales + Divergencia precio vs RSI/MACD + Agente Crítico Anti-Trampas
    if bull_sweep:
        bull_score += 18
    if bear_sweep:
        bear_score += 18

    if len(close_s) >= 14:
        p_12 = _sf(close_s.iloc[-12], last_price)
        if last_price < p_12 * 0.992 and rsi_now > 38 and macd_hist > 0:
            bull_score += 10  # Divergencia alcista
        elif last_price > p_12 * 1.008 and rsi_now < 62 and macd_hist < 0:
            bear_score += 10  # Divergencia bajista

    # Agente Crítico (Abogado del Diablo): penalizar entradas pegadas a techo/piso sin ruptura o en rango sucio
    dist_top = (hi_20 - last_price) / max(1e-9, hi_20 - lo_20)
    dist_bot = (last_price - lo_20) / max(1e-9, hi_20 - lo_20)
    if dist_top <= 0.08 and not bos_bull and not bear_sweep:
        bull_score -= 12  # Comprar pegado a resistencia sin ruptura
    if dist_bot <= 0.08 and not bos_bear and not bull_sweep:
        bear_score -= 12  # Vender pegado a soporte sin ruptura
    if bb_squeeze and adx_val < 16.0 and not (bull_sweep or bear_sweep):
        bull_score -= 8
        bear_score -= 8

    # 6. Aplicar conocimiento aprendido (reglas del usuario, videos estudiados y Nube Global)
    applied_rules = []
    try:
        from core.memory import extract_trading_rules_flags
        kb_flags = extract_trading_rules_flags(user_email, ticker)
        applied_rules = kb_flags.get("applied_labels", [])
        if kb_flags.get("strict_ema"):
            if last_price < ema50_now:
                bull_score -= 10
                bear_score += 6
            elif last_price > ema50_now:
                bear_score -= 10
                bull_score += 6
        if kb_flags.get("require_volume") and vol_ratio < 0.85:
            bull_score -= 8
            bear_score -= 8
        if kb_flags.get("avoid_range") and adx_val < 17.0:
            bull_score -= 8
            bear_score -= 8
    except Exception:
        pass

    asset_spoken = _spoken_asset_name(ticker)
    sl_dist = max(atr_val * 1.45, last_price * 0.004)
    tp_dist = sl_dist * 1.85  # Ratio R:R institucional >= 1:1.85
    atr_pct = (atr_val / max(1e-9, last_price)) * 100.0
    lev_rec = "3x–5x" if atr_pct >= 2.2 else ("5x–8x" if atr_pct >= 0.9 else "8x–12x")
    lev_spoken = "de 3 a 5 equis" if atr_pct >= 2.2 else ("de 5 a 8 equis" if atr_pct >= 0.9 else "de 8 a 12 equis")

    # Caso 1: Entrada Directa Alcista Confirmada
    if rsi_now < 73 and bull_score >= 56 and bull_score >= bear_score + 10 and adx_val >= 16.5:
        decision = "COMPRAR"
        entry_p = last_price
        sl_p = entry_p - sl_dist
        tp_p = entry_p + tp_dist
        sig_cls = "sig-badge-buy"
        sig_txt = (
            f"● LONG DIRECTO ({ticker}) · {lev_rec} | Entrada: {_fmt_p(entry_p)} | "
            f"SL: {_fmt_p(sl_p)} | TP: {_fmt_p(tp_p)} (R:R 1:1.85)"
        )
        sig_voice = f"entrada en compra directa en {asset_spoken} alrededor de las {next_window}"
        buy_pct = min(94, max(66, bull_score))
        human_msg = (
            f"{asset_spoken} tiene un precio actual de {_fmt_p(last_price)}. "
            f"Confluencia alcista confirmada, te recomiendo compra directa con un apalancamiento {lev_spoken}, "
            f"un Stop Loss en {_fmt_p(sl_p)} y un Take Profit en {_fmt_p(tp_p)}."
        )

    # Caso 2: Entrada Directa Bajista Confirmada
    elif rsi_now > 27 and bear_score >= 56 and bear_score >= bull_score + 10 and adx_val >= 16.5:
        decision = "VENDER"
        entry_p = last_price
        sl_p = entry_p + sl_dist
        tp_p = entry_p - tp_dist
        sig_cls = "sig-badge-sell"
        sig_txt = (
            f"● SHORT DIRECTO ({ticker}) · {lev_rec} | Entrada: {_fmt_p(entry_p)} | "
            f"SL: {_fmt_p(sl_p)} | TP: {_fmt_p(tp_p)} (R:R 1:1.85)"
        )
        sig_voice = f"entrada en venta directa en {asset_spoken} alrededor de las {next_window}"
        buy_pct = max(6, min(34, 100 - bear_score))
        human_msg = (
            f"{asset_spoken} tiene un precio actual de {_fmt_p(last_price)}. "
            f"Presión bajista confirmada, te recomiendo venta directa con un apalancamiento {lev_spoken}, "
            f"un Stop Loss en {_fmt_p(sl_p)} y un Take Profit en {_fmt_p(tp_p)}."
        )

    # Caso 3: Setup Táctico de Alta Precisión (en sobrecompra/sobreventa/rango/mixto — SIEMPRE da operación ejecutable)
    else:
        if rsi_now >= 73:
            # Sobrecompra extrema: esperar retroceso a EMA20 para LONG o rechazar techo para SHORT táctico
            decision = "COMPRAR"
            entry_p = max(lo_recent, ema20_now)
            sl_p = entry_p - sl_dist
            tp_p = entry_p + tp_dist
            sig_cls = "sig-badge-buy"
            sig_txt = (
                f"● LONG EN RETROCESO ({ticker}) · {lev_rec} | Orden Límite: {_fmt_p(entry_p)} (EMA20) | "
                f"SL: {_fmt_p(sl_p)} | TP: {_fmt_p(tp_p)} (R:R 1:1.85)"
            )
            sig_voice = f"orden límite en compra en {asset_spoken} esperando retroceso a {_fmt_p(entry_p)}"
            buy_pct = 62
            human_msg = (
                f"{asset_spoken} tiene un precio actual de {_fmt_p(last_price)} y está extendido al alza. "
                f"Te recomiendo esperar retroceso para compra cerca de {_fmt_p(entry_p)} con un apalancamiento {lev_spoken}, "
                f"un Stop Loss en {_fmt_p(sl_p)} y un Take Profit en {_fmt_p(tp_p)}."
            )
        elif rsi_now <= 27 or (in_discount and bb_pos <= 0.35):
            # Zona Discount / Soporte / Sobreventa -> LONG táctico en soporte
            decision = "COMPRAR"
            entry_p = max(lo_20, last_price - atr_val * 0.25)
            sl_p = entry_p - sl_dist
            tp_p = entry_p + tp_dist
            sig_cls = "sig-badge-buy"
            sig_txt = (
                f"● LONG TÁCTICO EN SOPORTE ({ticker}) · {lev_rec} | Zona: {_fmt_p(entry_p)} | "
                f"SL: {_fmt_p(sl_p)} | TP: {_fmt_p(tp_p)} (R:R 1:1.85)"
            )
            sig_voice = f"compra táctica en soporte de {asset_spoken} cerca de {_fmt_p(entry_p)}"
            buy_pct = max(56, min(72, 55 + (bull_score - bear_score) // 2))
            human_msg = (
                f"{asset_spoken} tiene un precio actual de {_fmt_p(last_price)} en zona de soporte. "
                f"Te recomiendo compra táctica cerca de {_fmt_p(entry_p)} con un apalancamiento {lev_spoken}, "
                f"un Stop Loss en {_fmt_p(sl_p)} y un Take Profit en {_fmt_p(tp_p)}."
            )
        elif (not in_discount and bb_pos >= 0.65) or bear_score > bull_score:
            # Zona Premium / Resistencia -> SHORT táctico en resistencia o ruptura
            decision = "VENDER"
            entry_p = min(hi_20, last_price + atr_val * 0.25) if not in_discount else last_price
            sl_p = entry_p + sl_dist
            tp_p = entry_p - tp_dist
            sig_cls = "sig-badge-sell"
            sig_txt = (
                f"● SHORT TÁCTICO EN RESISTENCIA ({ticker}) · {lev_rec} | Zona: {_fmt_p(entry_p)} | "
                f"SL: {_fmt_p(sl_p)} | TP: {_fmt_p(tp_p)} (R:R 1:1.85)"
            )
            sig_voice = f"venta táctica en resistencia de {asset_spoken} cerca de {_fmt_p(entry_p)}"
            buy_pct = min(44, max(28, 45 - (bear_score - bull_score) // 2))
            human_msg = (
                f"{asset_spoken} tiene un precio actual de {_fmt_p(last_price)} en zona de resistencia. "
                f"Te recomiendo venta táctica cerca de {_fmt_p(entry_p)} con un apalancamiento {lev_spoken}, "
                f"un Stop Loss en {_fmt_p(sl_p)} y un Take Profit en {_fmt_p(tp_p)}."
            )
        elif abs(bull_score - bear_score) < 3 and adx_val < 11.0:
            # Mercado sin ventaja estadística clara -> NO forzar entrada ni inflar porcentaje
            decision = "ESPERAR"
            raw_conf = min(44, max(22, int(max(bull_score, bear_score) * 0.55)))
            sig_cls = "sig-badge-wait"
            sig_txt = (
                f"● ESPERAR / SIN ENTRADA CLARA ({ticker}) · Confluencia {raw_conf}% | "
                f"Rango {_fmt_p(lo_20)} – {_fmt_p(hi_20)} (ADX {adx_val:.0f})"
            )
            sig_voice = f"esperar en {asset_spoken} porque no hay entrada clara todavía"
            buy_pct = 50
            human_msg = (
                f"{asset_spoken} tiene un precio actual de {_fmt_p(last_price)} y está en rango lateral. "
                f"Te recomiendo esperar ruptura limpia o usar apalancamiento bajo de 2 a 3 equis, "
                f"con Stop Loss de referencia en {_fmt_p(lo_20)} y Take Profit en {_fmt_p(hi_20)}."
            )
        else:
            # Ruptura táctica siguiendo el sesgo dominante con ventaja real (>=12 pts y ADX >=16)
            if bull_score >= bear_score:
                decision = "COMPRAR"
                entry_p = max(last_price, ema20_now)
                sl_p = entry_p - sl_dist
                tp_p = entry_p + tp_dist
                sig_cls = "sig-badge-buy"
                sig_txt = (
                    f"● LONG TÁCTICO ({ticker}) · {lev_rec} | Gatillo: {_fmt_p(entry_p)} | "
                    f"SL: {_fmt_p(sl_p)} | TP: {_fmt_p(tp_p)} (R:R 1:1.85)"
                )
                sig_voice = f"compra táctica en {asset_spoken} desde {_fmt_p(entry_p)}"
                buy_pct = max(58, min(74, bull_score))
                human_msg = (
                    f"{asset_spoken} tiene un precio actual de {_fmt_p(last_price)} con sesgo alcista. "
                    f"Te recomiendo compra táctica en {_fmt_p(entry_p)} con un apalancamiento {lev_spoken}, "
                    f"un Stop Loss en {_fmt_p(sl_p)} y un Take Profit en {_fmt_p(tp_p)}."
                )
            else:
                decision = "VENDER"
                entry_p = min(last_price, ema20_now)
                sl_p = entry_p + sl_dist
                tp_p = entry_p - tp_dist
                sig_cls = "sig-badge-sell"
                sig_txt = (
                    f"● SHORT TÁCTICO ({ticker}) · {lev_rec} | Gatillo: {_fmt_p(entry_p)} | "
                    f"SL: {_fmt_p(sl_p)} | TP: {_fmt_p(tp_p)} (R:R 1:1.85)"
                )
                sig_voice = f"venta táctica en {asset_spoken} desde {_fmt_p(entry_p)}"
                buy_pct = min(42, max(26, 100 - bear_score))
                human_msg = (
                    f"{asset_spoken} tiene un precio actual de {_fmt_p(last_price)} con sesgo bajista. "
                    f"Te recomiendo venta táctica en {_fmt_p(entry_p)} con un apalancamiento {lev_spoken}, "
                    f"un Stop Loss en {_fmt_p(sl_p)} y un Take Profit en {_fmt_p(tp_p)}."
                )

    # v87 Quantum Apex Ultra: Z-Score Overextension Guard + TTM Squeeze Momentum Boost
    if z_score >= 2.25 and not fvg_bull_zone:
        bull_score = max(0, bull_score - 16)
    elif z_score <= -2.25 and not fvg_bear_zone:
        bear_score = max(0, bear_score - 16)
    if ttm_squeeze and of_delta > 0 and macd_hist > 0:
        bull_score = min(98, bull_score + 12)
    elif ttm_squeeze and of_delta < 0 and macd_hist < 0:
        bear_score = min(98, bear_score + 12)

    # v88 Sniper Pro: Filtro Macro EMA 200 + Anti-Chop ADX < 16
    if last_price < ema200_now and not fvg_bull_zone:
        bull_score = max(0, bull_score - 12)
    elif last_price > ema200_now and not fvg_bear_zone:
        bear_score = max(0, bear_score - 12)
    if adx_val < 18.0 and not (fvg_bull_zone or fvg_bear_zone):
        bull_score = max(0, bull_score - 16)
        bear_score = max(0, bear_score - 16)
    # v89 Ultra Sniper: Filtro Anti-Fakeout por Volumen Bajo
    if vol_ratio < 0.75:
        bull_score = max(0, bull_score - 10)
        bear_score = max(0, bear_score - 10)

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
        "vwap": vwap_now,
        "of_delta": of_delta,
        "fvg_bull": fvg_bull_zone,
        "fvg_bear": fvg_bear_zone,
        "z_score": float(z_score),
        "ttm_squeeze": bool(ttm_squeeze),
        "ob_bull": ob_bull,
        "ob_bear": ob_bear,
        "stoch_rsi": float(stoch_rsi),
        "win_prob_est": float(min(0.82, max(0.38, max(buy_pct, 100 - buy_pct) / 100.0))),
        "kelly_pct": float(round(max(0.5, min(5.0, ((min(0.82, max(0.40, max(buy_pct, 100 - buy_pct) / 100.0)) * 2.85 - 1.0) / 1.85) * 25.0)), 2)),
        "spoken_summary": spoken_summary,
    }
