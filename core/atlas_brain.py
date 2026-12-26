"""Motor Cuantitativo Institucional y Conciencia Crítica de ATLAS (v104 Futures Precision).
Evalúa estructura de mercado (BOS/CHoCH), tendencia mayor (EMA 20/50/200 + HTF sintético 4x),
fuerza real (ADX 14), momentum + aceleración MACD, RSI/StochRSI, Bandas de Bollinger / TTM Squeeze,
Z-Score, VWAP, Order Flow Delta, Order Blocks, FVG, zonas Discount/Premium, volatilidad (ATR 14)
y gestión multi-objetivo (TP1 1:1.5 / TP2 1:2.4).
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
    raw = (
        ticker.split(":")[0]
        .replace("/USDT", "")
        .replace("/USD", "")
        .replace("-USD", "")
        .replace("=X", "")
        .replace("=F", "")
        .strip()
        .upper()
    )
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




def _compute_choppiness(df: pd.DataFrame, length: int = 14) -> float:
    """Choppiness Index (0-100). >= 61.8 indica rango sucio/lateral; <= 38.2 indica tendencia limpia."""
    try:
        high = df["High"].astype(float)
        low = df["Low"].astype(float)
        close = df["Close"].astype(float)
        tr = pd.concat(
            [
                (high - low).abs(),
                (high - close.shift(1)).abs(),
                (low - close.shift(1)).abs(),
            ],
            axis=1,
        ).max(axis=1)
        tr_sum = tr.rolling(length).sum()
        hi_n = high.rolling(length).max()
        lo_n = low.rolling(length).min()
        rng = (hi_n - lo_n).replace(0, np.nan)
        chop = 100.0 * np.log10((tr_sum / rng).clip(lower=1e-9)) / np.log10(float(length))
        chop = chop.dropna()
        return float(np.clip(chop.iloc[-1], 0.0, 100.0)) if not chop.empty else 50.0
    except Exception:
        return 50.0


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
    """Evalúa confluencia multi-factor con TODOS los filtros activos antes de decidir."""

    def _sf(v, default: float) -> float:
        try:
            fv = float(v)
            return fv if np.isfinite(fv) else default
        except Exception:
            return default

    close_s = (
        pd.to_numeric(df["Close"], errors="coerce")
        .replace([np.inf, -np.inf], np.nan)
        .ffill()
        .bfill()
    )
    last_price = _sf(close_s.iloc[-1], 1.0)
    rsi_now = _sf(rsi_now, 50.0)
    ema20_now = _sf(ema20_now, last_price)
    ema50_now = _sf(ema50_now, last_price)
    macd_hist = _sf(macd_hist, 0.0)
    atr_val = max(last_price * 0.001, _sf(atr_val, last_price * 0.005))
    vol_ratio = max(0.0, _sf(vol_ratio, 1.0))

    adx_val = _sf(_compute_adx(df, length=14), 20.0)
    chop_val = _sf(_compute_choppiness(df, length=14), 50.0)
    ema200_series = close_s.ewm(span=max(1, min(200, len(df))), adjust=False).mean()
    ema200_now = _sf(ema200_series.iloc[-1], last_price)

    # Tendencia sintética en temporalidad superior (4x agrupado)
    htf_bias = 0  # +1 alcista, -1 bajista, 0 neutro
    try:
        if len(close_s) >= 24:
            htf_c = close_s.iloc[::4] if len(close_s) >= 48 else close_s.rolling(4).mean().dropna().iloc[::2]
            if len(htf_c) >= 6:
                htf_e5 = float(htf_c.ewm(span=5, adjust=False).mean().iloc[-1])
                htf_e12 = float(htf_c.ewm(span=12, adjust=False).mean().iloc[-1])
                if htf_e5 > htf_e12 * 1.0005:
                    htf_bias = 1
                elif htf_e5 < htf_e12 * 0.9995:
                    htf_bias = -1
    except Exception:
        pass

    # Aceleración real del histograma MACD (evita entrar cuando el momentum ya se apaga)
    macd_accel = 0
    try:
        if len(close_s) >= 30:
            ema12 = close_s.ewm(span=12, adjust=False).mean()
            ema26 = close_s.ewm(span=26, adjust=False).mean()
            macd_line = ema12 - ema26
            sig_line = macd_line.ewm(span=9, adjust=False).mean()
            hist_s = macd_line - sig_line
            if len(hist_s) >= 3:
                if float(hist_s.iloc[-1]) > float(hist_s.iloc[-2]) > float(hist_s.iloc[-3]):
                    macd_accel = 1
                elif float(hist_s.iloc[-1]) < float(hist_s.iloc[-2]) < float(hist_s.iloc[-3]):
                    macd_accel = -1
    except Exception:
        pass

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
    open_s = (
        pd.to_numeric(df["Open"], errors="coerce").ffill().bfill()
        if "Open" in df.columns
        else close_s
    )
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

    # Rechazo OHLC (mecha real de rechazo en extremo de 10–20 velas + cierre dentro de zona)
    prev20_lo = float(df["Low"].iloc[-21:-1].min()) if len(df) >= 22 else prev10_lo
    prev20_hi = float(df["High"].iloc[-21:-1].max()) if len(df) >= 22 else prev10_hi
    body_r = abs(last_price - last_op) / last_rng
    rechazo_bull = (
        lower_wick_r >= 0.42
        and upper_wick_r <= 0.22
        and last_lo <= prev10_lo * 1.0015
        and last_price >= min(prev10_lo, prev20_lo)
        and (last_price >= last_op or body_r <= 0.38)
    )
    rechazo_bear = (
        upper_wick_r >= 0.42
        and lower_wick_r <= 0.22
        and last_hi >= prev10_hi * 0.9985
        and last_price <= max(prev10_hi, prev20_hi)
        and (last_price <= last_op or body_r <= 0.38)
    )

    bb_width = (bb_upper - bb_lower) / max(1e-9, sma20)
    bb_squeeze = bb_width < 0.035

    bull_score = 0
    bear_score = 0

    # 1. Tendencia institucional (EMA 20/50/200 + HTF 4x)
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

    if htf_bias == 1:
        bull_score += 10
    elif htf_bias == -1:
        bear_score += 10

    # 2. Estructura (BOS), Rechazo OHLC y zona Discount/Premium
    if bos_bull:
        bull_score += 20
    elif bos_bear:
        bear_score += 20

    if rechazo_bull:
        bull_score += 18
    elif rechazo_bear:
        bear_score += 18

    if in_discount and rsi_now < 48:
        bull_score += 10
    elif (not in_discount) and rsi_now > 52:
        bear_score += 10

    # 3. Momentum (RSI + MACD + Aceleración)
    if 46 <= rsi_now <= 68 and macd_hist > 0:
        bull_score += 18
    elif 32 <= rsi_now <= 54 and macd_hist < 0:
        bear_score += 18
    elif macd_hist > 0:
        bull_score += 8
    elif macd_hist < 0:
        bear_score += 8

    if macd_accel == 1:
        bull_score += 7
    elif macd_accel == -1:
        bear_score += 7

    # 4. Estrategia ganadora + volumen
    if bool(winner.get("last_entry", False)):
        bull_score += 12
    if bool(winner.get("last_exit", False)):
        bear_score += 12

    if vol_ratio >= 1.12:
        if bull_score >= bear_score:
            bull_score += 8
        else:
            bear_score += 8
    elif vol_ratio < 0.72 and (bos_bull or bos_bear):
        if bos_bull:
            bull_score -= 10
        if bos_bear:
            bear_score -= 10

    # 5. VWAP Institucional + Fair Value Gaps (FVG) + Order Flow Delta Absorption
    vwap_now = last_price
    fvg_bull_zone = None
    fvg_bear_zone = None
    of_delta = 0.0
    try:
        if len(df) >= 20:
            tp_s = (df["High"].astype(float) + df["Low"].astype(float) + close_s) / 3.0
            vol_s = (
                df["Volume"].astype(float).clip(lower=1.0)
                if "Volume" in df.columns
                else pd.Series(1.0, index=df.index)
            )
            vwap_now = float(
                (tp_s.tail(30) * vol_s.tail(30)).sum() / max(1e-9, vol_s.tail(30).sum())
            )
            rng_5 = (df["High"].astype(float).tail(5) - df["Low"].astype(float).tail(5)).clip(
                lower=1e-9
            )
            buy_pres = ((close_s.tail(5) - df["Low"].astype(float).tail(5)) / rng_5) * 2.0 - 1.0
            of_delta = float(
                (buy_pres * vol_s.tail(5)).sum() / max(1e-9, vol_s.tail(5).sum())
            )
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

    # 6. Z-Score + TTM Squeeze (BB vs Keltner) + Order Blocks + StochRSI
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
                if cl_arr[idx_k] < op_arr[idx_k] and cl_arr[idx_k + 2] > hi25[idx_k]:
                    ob_bull = (float(lo25[idx_k]), float(hi25[idx_k]))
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

    # 7. Barridas de liquidez institucionales + Divergencia precio vs RSI/MACD + Agente Crítico Anti-Trampas
    if bull_sweep:
        bull_score += 18
    if bear_sweep:
        bear_score += 18

    if len(close_s) >= 14:
        p_12 = _sf(close_s.iloc[-12], last_price)
        if last_price < p_12 * 0.992 and rsi_now > 38 and macd_hist > 0:
            bull_score += 10
        elif last_price > p_12 * 1.008 and rsi_now < 62 and macd_hist < 0:
            bear_score += 10

    dist_top = (hi_20 - last_price) / max(1e-9, hi_20 - lo_20)
    dist_bot = (last_price - lo_20) / max(1e-9, hi_20 - lo_20)
    if dist_top <= 0.08 and not bos_bull and not bear_sweep:
        bull_score -= 12
    if dist_bot <= 0.08 and not bos_bear and not bull_sweep:
        bear_score -= 12
    if bb_squeeze and adx_val < 16.0 and not (bull_sweep or bear_sweep):
        bull_score -= 8
        bear_score -= 8

    # 8. FILTROS CRÍTICOS CORREGIDOS (AHORA SE APLICAN ANTES DE DECIDIR!)
    if z_score >= 2.25 and not fvg_bull_zone:
        bull_score = max(0, bull_score - 16)
    elif z_score <= -2.25 and not fvg_bear_zone:
        bear_score = max(0, bear_score - 16)
    if ttm_squeeze and of_delta > 0 and macd_hist > 0:
        bull_score = min(98, bull_score + 12)
    elif ttm_squeeze and of_delta < 0 and macd_hist < 0:
        bear_score = min(98, bear_score + 12)

    # Filtro Macro EMA 200 + Anti-Chop ADX < 18 + Anti-Fakeout por Volumen Bajo
    if last_price < ema200_now and not fvg_bull_zone and not bull_sweep:
        bull_score = max(0, bull_score - 12)
    elif last_price > ema200_now and not fvg_bear_zone and not bear_sweep:
        bear_score = max(0, bear_score - 12)

    if adx_val < 18.0 and not (fvg_bull_zone or fvg_bear_zone or bull_sweep or bear_sweep):
        bull_score = max(0, bull_score - 16)
        bear_score = max(0, bear_score - 16)

    if vol_ratio < 0.75:
        bull_score = max(0, bull_score - 10)
        bear_score = max(0, bear_score - 10)

    # Filtro institucional Choppiness Index (14) — bloquea rangos sucios solapados
    if chop_val >= 61.8 and not (bull_sweep or bear_sweep or ob_bull or ob_bear):
        bull_score = max(0, bull_score - 16)
        bear_score = max(0, bear_score - 16)
    elif chop_val <= 40.0 and adx_val >= 20.0:
        if bull_score >= bear_score:
            bull_score = min(98, bull_score + 6)
        else:
            bear_score = min(98, bear_score + 6)

    # Veto de mecha de trampa (no comprar tras rechazo largo arriba ni vender tras rechazo largo abajo)
    if upper_wick_r >= 0.55 and not bos_bull:
        bull_score = max(0, bull_score - 12)
    if lower_wick_r >= 0.55 and not bos_bear:
        bear_score = max(0, bear_score - 12)

    # 9. Reglas aprendidas del usuario y Nube Global
    try:
        from core.memory import extract_trading_rules_flags

        kb_flags = extract_trading_rules_flags(user_email, ticker)
        if kb_flags.get("strict_ema"):
            if last_price < ema50_now:
                bull_score = max(0, bull_score - 10)
                bear_score += 6
            elif last_price > ema50_now:
                bear_score = max(0, bear_score - 10)
                bull_score += 6
        if kb_flags.get("require_volume") and vol_ratio < 0.85:
            bull_score = max(0, bull_score - 8)
            bear_score = max(0, bear_score - 8)
        if kb_flags.get("avoid_range") and adx_val < 17.0:
            bull_score = max(0, bull_score - 8)
            bear_score = max(0, bear_score - 8)
    except Exception:
        pass

    bull_score = max(0, min(98, int(bull_score)))
    bear_score = max(0, min(98, int(bear_score)))

    asset_spoken = _spoken_asset_name(ticker)
    sl_dist = max(atr_val * 1.45, last_price * 0.004)
    tp1_dist = sl_dist * 1.50
    tp2_dist = sl_dist * 2.40
    atr_pct = (atr_val / max(1e-9, last_price)) * 100.0
    lev_rec = "3x–5x" if atr_pct >= 2.2 else ("5x–8x" if atr_pct >= 0.9 else "8x–12x")
    lev_spoken = (
        "de 3 a 5 equis"
        if atr_pct >= 2.2
        else ("de 5 a 8 equis" if atr_pct >= 0.9 else "de 8 a 12 equis")
    )

    score_diff = abs(bull_score - bear_score)
    quality_tier = "C ESPERAR"

    # Caso 1: Entrada Directa Alcista Confirmada (A+ ELITE o A FUERTE)
    if rsi_now < 72 and bull_score >= 58 and bull_score >= bear_score + 12 and adx_val >= 17.0:
        decision = "COMPRAR"
        quality_tier = "A+ ELITE" if (bull_score >= 78 and score_diff >= 24 and htf_bias >= 0 and chop_val < 54.0) else "A FUERTE"
        entry_p = last_price
        sl_p = entry_p - sl_dist
        tp1_p = entry_p + tp1_dist
        tp2_p = entry_p + tp2_dist
        sig_cls = "sig-badge-buy"
        sig_txt = (
            f"● [{quality_tier}] LONG DIRECTO ({ticker}) · {lev_rec} | Entrada: {_fmt_p(entry_p)} | "
            f"SL: {_fmt_p(sl_p)} | TP1: {_fmt_p(tp1_p)} (1:1.5) · TP2: {_fmt_p(tp2_p)} (1:2.4)"
        )
        sig_voice = f"entrada en compra directa en {asset_spoken} alrededor de las {next_window}"
        buy_pct = min(94, max(68, bull_score))
        human_msg = (
            f"{asset_spoken} tiene un precio actual de {_fmt_p(last_price)}. "
            f"Setup {quality_tier} alcista confirmado, te recomiendo compra directa con apalancamiento {lev_spoken}, "
            f"Stop Loss en {_fmt_p(sl_p)}, primer objetivo en {_fmt_p(tp1_p)} y segundo en {_fmt_p(tp2_p)}."
        )

    # Caso 2: Entrada Directa Bajista Confirmada (A+ ELITE o A FUERTE)
    elif rsi_now > 28 and bear_score >= 58 and bear_score >= bull_score + 12 and adx_val >= 17.0:
        decision = "VENDER"
        quality_tier = "A+ ELITE" if (bear_score >= 78 and score_diff >= 24 and htf_bias <= 0 and chop_val < 54.0) else "A FUERTE"
        entry_p = last_price
        sl_p = entry_p + sl_dist
        tp1_p = entry_p - tp1_dist
        tp2_p = entry_p - tp2_dist
        sig_cls = "sig-badge-sell"
        sig_txt = (
            f"● [{quality_tier}] SHORT DIRECTO ({ticker}) · {lev_rec} | Entrada: {_fmt_p(entry_p)} | "
            f"SL: {_fmt_p(sl_p)} | TP1: {_fmt_p(tp1_p)} (1:1.5) · TP2: {_fmt_p(tp2_p)} (1:2.4)"
        )
        sig_voice = f"entrada en venta directa en {asset_spoken} alrededor de las {next_window}"
        buy_pct = max(6, min(32, 100 - bear_score))
        human_msg = (
            f"{asset_spoken} tiene un precio actual de {_fmt_p(last_price)}. "
            f"Setup {quality_tier} bajista confirmado, te recomiendo venta directa con apalancamiento {lev_spoken}, "
            f"Stop Loss en {_fmt_p(sl_p)}, primer objetivo en {_fmt_p(tp1_p)} y segundo en {_fmt_p(tp2_p)}."
        )

    # Caso 3: Mercado en rango sucio o sin ventaja clara -> ESPERAR sin forzar
    elif score_diff < 8 or (adx_val < 15.0 and not (bull_sweep or bear_sweep or ob_bull or ob_bear)):
        decision = "ESPERAR"
        quality_tier = "C ESPERAR"
        raw_conf = min(46, max(24, int(max(bull_score, bear_score) * 0.62)))
        sig_cls = "sig-badge-wait"
        sig_txt = (
            f"● [C ESPERAR] SIN VENTAJA CLARA ({ticker}) · Confluencia {raw_conf}% | "
            f"Rango {_fmt_p(lo_20)} – {_fmt_p(hi_20)} (ADX {adx_val:.0f})"
        )
        sig_voice = f"esperar en {asset_spoken} porque no hay entrada clara todavía"
        buy_pct = 50
        human_msg = (
            f"{asset_spoken} está en rango o sin ventaja clara en {_fmt_p(last_price)}. "
            f"Mejor esperar ruptura limpia del rango {_fmt_p(lo_20)} a {_fmt_p(hi_20)}."
        )

    # Caso 4: Setup Táctico de Alta Precisión (B TÁCTICA)
    else:
        quality_tier = "B TÁCTICA"
        if rsi_now >= 72:
            decision = "COMPRAR"
            entry_p = max(lo_recent, ema20_now)
            sl_p = entry_p - sl_dist
            tp1_p = entry_p + tp1_dist
            tp2_p = entry_p + tp2_dist
            sig_cls = "sig-badge-buy"
            sig_txt = (
                f"● [B TÁCTICA] LONG EN RETROCESO ({ticker}) · {lev_rec} | Orden Límite: {_fmt_p(entry_p)} | "
                f"SL: {_fmt_p(sl_p)} | TP1: {_fmt_p(tp1_p)} · TP2: {_fmt_p(tp2_p)}"
            )
            sig_voice = f"orden límite en compra en {asset_spoken} esperando retroceso a {_fmt_p(entry_p)}"
            buy_pct = 62
            human_msg = (
                f"{asset_spoken} está extendido al alza. Espera retroceso para compra cerca de {_fmt_p(entry_p)} "
                f"con apalancamiento {lev_spoken}, SL en {_fmt_p(sl_p)} y TP1 en {_fmt_p(tp1_p)}."
            )
        elif rsi_now <= 28 or (in_discount and bb_pos <= 0.35 and bull_score >= bear_score):
            decision = "COMPRAR"
            entry_p = max(lo_20, last_price - atr_val * 0.25)
            sl_p = entry_p - sl_dist
            tp1_p = entry_p + tp1_dist
            tp2_p = entry_p + tp2_dist
            sig_cls = "sig-badge-buy"
            sig_txt = (
                f"● [B TÁCTICA] LONG EN SOPORTE ({ticker}) · {lev_rec} | Zona: {_fmt_p(entry_p)} | "
                f"SL: {_fmt_p(sl_p)} | TP1: {_fmt_p(tp1_p)} · TP2: {_fmt_p(tp2_p)}"
            )
            sig_voice = f"compra táctica en soporte de {asset_spoken} cerca de {_fmt_p(entry_p)}"
            buy_pct = max(56, min(70, 55 + (bull_score - bear_score) // 2))
            human_msg = (
                f"{asset_spoken} está en zona de soporte cerca de {_fmt_p(entry_p)}. "
                f"Compra táctica con apalancamiento {lev_spoken}, SL en {_fmt_p(sl_p)} y TP1 en {_fmt_p(tp1_p)}."
            )
        elif bear_score > bull_score:
            decision = "VENDER"
            entry_p = min(hi_20, last_price + atr_val * 0.25) if not in_discount else min(last_price, ema20_now)
            sl_p = entry_p + sl_dist
            tp1_p = entry_p - tp1_dist
            tp2_p = entry_p - tp2_dist
            sig_cls = "sig-badge-sell"
            sig_txt = (
                f"● [B TÁCTICA] SHORT EN RESISTENCIA ({ticker}) · {lev_rec} | Zona: {_fmt_p(entry_p)} | "
                f"SL: {_fmt_p(sl_p)} | TP1: {_fmt_p(tp1_p)} · TP2: {_fmt_p(tp2_p)}"
            )
            sig_voice = f"venta táctica en resistencia de {asset_spoken} cerca de {_fmt_p(entry_p)}"
            buy_pct = min(44, max(30, 45 - (bear_score - bull_score) // 2))
            human_msg = (
                f"Te veo una venta en {asset_spoken} cerca de {_fmt_p(entry_p)}. "
                f"Venta táctica con apalancamiento {lev_spoken}, SL en {_fmt_p(sl_p)} y TP1 en {_fmt_p(tp1_p)}."
            )
        else:
            decision = "COMPRAR"
            entry_p = max(last_price, ema20_now)
            sl_p = entry_p - sl_dist
            tp1_p = entry_p + tp1_dist
            tp2_p = entry_p + tp2_dist
            sig_cls = "sig-badge-buy"
            sig_txt = (
                f"● [B TÁCTICA] LONG ({ticker}) · {lev_rec} | Gatillo: {_fmt_p(entry_p)} | "
                f"SL: {_fmt_p(sl_p)} | TP1: {_fmt_p(tp1_p)} · TP2: {_fmt_p(tp2_p)}"
            )
            sig_voice = f"compra táctica en {asset_spoken} desde {_fmt_p(entry_p)}"
            buy_pct = max(56, min(70, bull_score))
            human_msg = (
                f"Te veo una compra en {asset_spoken} desde {_fmt_p(entry_p)}. "
                f"Compra táctica con apalancamiento {lev_spoken}, SL en {_fmt_p(sl_p)} y TP1 en {_fmt_p(tp1_p)}."
            )

    # Voz directa sin saludos ni "sesgo" genérico: alineada 100% con la dirección real (decision)
    if decision == "COMPRAR":
        spoken_summary = f"Te veo una compra en {asset_spoken}. TP en {_fmt_p(tp1_p).replace('$', '')} dólares y SL en {_fmt_p(sl_p).replace('$', '')} dólares."
    elif decision == "VENDER":
        spoken_summary = f"Te veo una venta en {asset_spoken}. TP en {_fmt_p(tp1_p).replace('$', '')} dólares y SL en {_fmt_p(sl_p).replace('$', '')} dólares."
    else:
        spoken_summary = f"No te veo una operación clara en {asset_spoken} ahorita."

    return {
        "decision": decision,
        "quality_tier": quality_tier,
        "sig_cls": sig_cls,
        "sig_txt": sig_txt,
        "sig_voice": sig_voice,
        "buy_pct": max(5, min(95, int(buy_pct))),
        "adx": adx_val,
        "choppiness": chop_val,
        "ema200": ema200_now,
        "htf_bias": htf_bias,
        "macd_accel": macd_accel,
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
        "win_prob_est": float(min(0.84, max(0.38, max(buy_pct, 100 - buy_pct) / 100.0))),
        "kelly_pct": float(
            round(
                max(
                    0.5,
                    min(
                        5.0,
                        ((min(0.84, max(0.40, max(buy_pct, 100 - buy_pct) / 100.0)) * 2.85 - 1.0) / 1.85) * 25.0,
                    ),
                ),
                2,
            )
        ),
        "spoken_summary": spoken_summary,
    }


def evaluate_multi_confluence(candles):
    """Real multi-factor OHLC precision filter: Rechazo OHLC + EMA alignment + ER10 chop guard + ATR check."""
    if not candles or len(candles) < 22:
        return {"signal": "ESPERAR", "score": 0, "er10": 0.0, "reason": "Histórico insuficiente (<22 velas)"}
    closes = [float(c["close"]) for c in candles]
    opens = [float(c["open"]) for c in candles]
    highs = [float(c["high"]) for c in candles]
    lows = [float(c["low"]) for c in candles]

    def _ema(vals, p):
        k = 2.0 / (p + 1.0)
        e = vals[0]
        for v in vals[1:]:
            e = v * k + e * (1.0 - k)
        return e

    ema9 = _ema(closes[-22:], 9)
    ema21 = _ema(closes[-22:], 21)

    # Efficiency ratio (last 10 candles) — anti-chop guard
    net_move = abs(closes[-1] - closes[-11])
    path = sum(abs(closes[i] - closes[i - 1]) for i in range(len(closes) - 10, len(closes)))
    er10 = (net_move / path) if path > 1e-9 else 0.0

    # Last candle anatomy (Rechazo OHLC)
    o, c, h, l = opens[-1], closes[-1], highs[-1], lows[-1]
    rng = max(1e-9, h - l)
    body = abs(c - o)
    upper_wick = h - max(o, c)
    lower_wick = min(o, c) - l
    lw_r = lower_wick / rng
    uw_r = upper_wick / rng

    # Extreme of last 14 candles
    win_hi = max(highs[-15:-1])
    win_lo = min(lows[-15:-1])

    bull_pts, bear_pts, notes = 0, 0, []
    if ema9 > ema21:
        bull_pts += 22
        notes.append("EMA9>EMA21")
    elif ema9 < ema21:
        bear_pts += 22
        notes.append("EMA9<EMA21")

    if lw_r >= 0.42 and uw_r <= 0.22 and l <= win_lo * 1.0005:
        bull_pts += 38
        notes.append("Rechazo alcista OHLC")
    if uw_r >= 0.42 and lw_r <= 0.22 and h >= win_hi * 0.9995:
        bear_pts += 38
        notes.append("Rechazo bajista OHLC")

    if body / rng >= 0.25:
        if c > o:
            bull_pts += 15
        elif c < o:
            bear_pts += 15

    if er10 >= 0.24:
        if bull_pts > bear_pts:
            bull_pts += 20
        elif bear_pts > bull_pts:
            bear_pts += 20
        notes.append(f"ER10={er10:.2f}")
    else:
        return {"signal": "ESPERAR", "score": max(bull_pts, bear_pts), "er10": round(er10, 3), "reason": f"Mercado lateral / serrucho (ER10={er10:.2f})"}

    best = max(bull_pts, bear_pts)
    if bull_pts >= 75 and bull_pts > bear_pts + 15:
        return {"signal": "CALL", "score": min(100, bull_pts), "er10": round(er10, 3), "reason": " · ".join(notes)}
    if bear_pts >= 75 and bear_pts > bull_pts + 15:
        return {"signal": "PUT", "score": min(100, bear_pts), "er10": round(er10, 3), "reason": " · ".join(notes)}
    return {"signal": "ESPERAR", "score": best, "er10": round(er10, 3), "reason": "Sin confluencia suficiente"}
