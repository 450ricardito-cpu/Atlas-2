"""Motor especialista de BOTs de ATLAS (v153).

Ensamble multi-factor y multi-estrategia sobre VELAS CERRADAS (sin repaint):
tendencia (EMA/ADX) + momentum (MACD/ROC) + RSI + Bollinger + estocástico +
confirmación de vela + alineación en temporalidad superior + filtro de régimen
(ADX/choppiness/volatilidad). Cada estrategia conocida del catálogo aporta un
voto ponderado; solo se emite señal con puntaje alto, acuerdo direccional alto
y régimen operable. Si no hay confluencia -> ESPERAR con el motivo explicado.

Honestidad: esto NO garantiza aciertos. Ningún sistema puede prometer que
"no se equivoque". El gate está diseñado para operar menos y mejor, y cada
decisión guarda su desglose para auditar por qué se tomó.

Fuentes de datos (sin claves): Binance público para cripto; Yahoo Finance
como respaldo para forex/índices. Solo se usan velas cerradas para decidir.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.indicators import adx, atr, bbands, ema, macd, rsi, sanitize_ohlcv, stoch

TF_SECONDS = {
    "1 min": 60, "1m": 60, "2 min": 120, "2m": 120, "5 min": 300, "5m": 300,
    "15 min": 900, "15m": 900, "30 min": 1800, "30m": 1800, "1H": 3600, "1h": 3600,
}
BINANCE_INTERVAL = {
    60: "1m", 120: "2m", 300: "5m", 900: "15m", 1800: "30m", 3600: "1h",
}
HTF_SECONDS = {60: 300, 120: 900, 300: 900, 900: 3600, 1800: 3600, 3600: 14400}

EXPIRY_SECONDS = {"1 min": 60, "2 min": 120, "5 min": 300, "15 min": 900, "30 min": 1800, "1 h": 3600}

STRATEGY_KEYS = {
    "Rechazo OHLC v2": "rechazo",
    "Estallido de rango": "estallido",
    "Extremos de fuerza": "extremos",
    "Pulso de rango": "pulso",
    "Atlas Auto · Ensemble": "auto",
}

# Pesos por estrategia (filas deben sumar ~1.0 entre factores direccionales)
_WEIGHTS = {
    "auto":     {"tendencia": 0.22, "macd": 0.16, "rsi": 0.12, "bollinger": 0.12, "stoch": 0.10, "roc": 0.10, "vela": 0.10, "rechazo": 0.08, "volumen": 0.06, "divergencia": 0.07},
    "rechazo":  {"tendencia": 0.14, "macd": 0.10, "rsi": 0.16, "bollinger": 0.14, "stoch": 0.12, "roc": 0.06, "vela": 0.12, "rechazo": 0.16, "volumen": 0.05, "divergencia": 0.10},
    "estallido": {"tendencia": 0.20, "macd": 0.16, "rsi": 0.08, "bollinger": 0.20, "stoch": 0.08, "roc": 0.14, "vela": 0.08, "rechazo": 0.06, "volumen": 0.10, "divergencia": 0.04},
    "extremos": {"tendencia": 0.12, "macd": 0.12, "rsi": 0.26, "bollinger": 0.14, "stoch": 0.14, "roc": 0.08, "vela": 0.06, "rechazo": 0.08, "volumen": 0.04, "divergencia": 0.14},
    "pulso":    {"tendencia": 0.14, "macd": 0.12, "rsi": 0.14, "bollinger": 0.12, "stoch": 0.22, "roc": 0.08, "vela": 0.10, "rechazo": 0.08, "volumen": 0.08, "divergencia": 0.06},
}

MIN_SCORE = 0.60        # puntaje direccional mínimo (0..1 en la dirección)
MIN_AGREEMENT = 0.62    # acuerdo ponderado entre factores


def yf_symbol(pair: str) -> str:
    p = (pair or "").upper().strip().replace("-OTC", "").replace("/", "").split(":")[0]
    if p.endswith("USDT"):
        return p[:-4] + "-USD"
    if p.endswith("USD") and len(p) > 3:
        return p[:-3] + "=X"
    return p or "BTC-USD"


def binance_symbol(pair: str) -> str | None:
    p = (pair or "").upper().strip().replace("-OTC", "").replace("/", "").split(":")[0]
    if p.endswith("USDT"):
        return p
    if p.endswith("USD") and len(p) > 3:
        return p[:-3] + "USDT"
    return None


def fetch_candles(pair: str, tf_seconds: int, limit: int = 300):
    """Devuelve (df OHLCV solo velas cerradas con DatetimeIndex UTC, precio_actual, fuente, err)."""
    interval = BINANCE_INTERVAL.get(int(tf_seconds))
    sym = binance_symbol(pair)
    if sym and interval:
        try:
            import requests
            r = requests.get(
                "https://api.binance.com/api/v3/klines",
                params={"symbol": sym, "interval": interval, "limit": int(limit) + 1},
                timeout=12,
            )
            rows = r.json() if r.status_code == 200 else []
            if isinstance(rows, list) and len(rows) >= 65:
                df = pd.DataFrame(rows, columns=["ts", "Open", "High", "Low", "Close", "Volume", "ct", "qv", "n", "tb", "tq", "ig"])
                ts_idx = pd.to_datetime(pd.to_numeric(df["ts"], errors="coerce"), unit="ms", utc=True)
                df = df.set_index(ts_idx)
                df = df[df.index.notna()]
                df = sanitize_ohlcv(df)
                if len(df) >= 65:
                    # la última vela de Binance aún está abierta: se descarta para decidir
                    return df.iloc[:-1], float(df["Close"].iloc[-1]), "Binance", ""
        except Exception:
            pass
    # Respaldo Yahoo Finance
    try:
        import yfinance as yf
        yf_interval = {60: "1m", 120: "2m", 300: "5m", 900: "15m", 1800: "30m", 3600: "60m"}.get(int(tf_seconds), "5m")
        period = "5d" if yf_interval in ("1m", "2m", "5m", "15m") else "60d"
        df = yf.download(yf_symbol(pair), period=period, interval=yf_interval, progress=False, threads=False)
        if df is not None and len(df) >= 65:
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = [c[0] for c in df.columns]
            if isinstance(df.index, pd.DatetimeIndex):
                df.index = df.index.tz_localize("UTC") if df.index.tz is None else df.index.tz_convert("UTC")
            df = sanitize_ohlcv(df)
            if len(df) >= 65:
                return df.iloc[:-1], float(df["Close"].iloc[-1]), "Yahoo Finance", ""
        return None, 0.0, "", "Datos insuficientes"
    except Exception as exc:
        return None, 0.0, "", f"Sin datos ({type(exc).__name__})"


def _clamp(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    if not np.isfinite(x):
        return 0.0
    return float(max(lo, min(hi, x)))


def _choppiness(high: pd.Series, low: pd.Series, close: pd.Series, length: int = 14) -> float:
    """Índice de choppiness (0-100): >=61.8 = mercado lateral/serrucho."""
    try:
        h = high.astype(float)
        l = low.astype(float)
        c = close.astype(float)
        prev_c = c.shift(1).fillna(c)
        tr = pd.concat([(h - l).abs(), (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
        tr_sum = tr.rolling(length).sum()
        hh = h.rolling(length).max()
        ll = l.rolling(length).min()
        rng = (hh - ll).replace(0.0, np.nan)
        val = 100.0 * np.log10((tr_sum / rng).clip(lower=1e-9)) / np.log10(float(length))
        val = val.replace([np.inf, -np.inf], np.nan).dropna()
        return float(np.clip(val.iloc[-1], 0.0, 100.0)) if not val.empty else 50.0
    except Exception:
        return 50.0


def _last(series) -> float:
    try:
        return float(series.iloc[-1])
    except Exception:
        return 0.0


def evaluate(df: pd.DataFrame, strategy_name: str = "Atlas Auto · Ensemble", df_htf: pd.DataFrame | None = None, min_score: float | None = None) -> dict:
    """Evalúa un conjunto de velas CERRADAS. Devuelve señal + desglose auditable."""
    out = {"signal": "ESPERAR", "score": 0.0, "detail": "", "factors": {}, "price": 0.0,
           "candle_ts": "", "candle_epoch": 0.0, "regime": "desconocido"}
    if df is None or len(df) < 65:
        out["detail"] = "Datos insuficientes"
        return out
    df = sanitize_ohlcv(df)
    close = df["Close"].astype(float)
    high, low, open_ = df["High"].astype(float), df["Low"].astype(float), df["Open"].astype(float)
    price = float(close.iloc[-1])
    out["price"] = price
    try:
        last_idx = df.index[-1]
        if hasattr(last_idx, "isoformat"):
            out["candle_ts"] = last_idx.isoformat()
            out["candle_epoch"] = float(pd.Timestamp(last_idx).timestamp())
        else:
            out["candle_ts"] = f"len:{len(df)}:{price:.6g}"
    except Exception:
        out["candle_ts"] = f"len:{len(df)}:{price:.6g}"

    e20, e50 = ema(close, 20), ema(close, 50)
    rsi_s = rsi(close, 14)
    macd_df = macd(close)
    macd_hist = macd_df.iloc[:, 1]
    bb = bbands(close)
    bbl, bbm, bbu = bb.iloc[:, 0], bb.iloc[:, 1], bb.iloc[:, 2]  # indicators.bbands: BBL, BBM, BBU
    bb_width = ((bbu - bbl) / bbm.replace(0.0, np.nan)).fillna(0.0)
    pct_b = ((close - bbl) / (bbu - bbl).replace(0.0, np.nan)).fillna(0.5)
    st = stoch(high, low, close)
    stk = st.iloc[:, 0]
    adx_df = adx(high, low, close)
    adx_v = _last(adx_df.iloc[:, 0]); dmp, dmn = _last(adx_df.iloc[:, 1]), _last(adx_df.iloc[:, 2])
    chop = _choppiness(high, low, close)
    atr_s = atr(high, low, close, 14)
    atr_last = _last(atr_s)
    atr_pct = _last(atr_s / close.replace(0.0, np.nan) * 100.0)
    atr_hist = (atr_s / close.replace(0.0, np.nan) * 100.0).rolling(50).rank(pct=True).iloc[-1]
    roc = (close.iloc[-1] / close.iloc[-11] - 1.0) * 100.0 if len(close) > 11 else 0.0
    rsi_v, macd_h = _last(rsi_s), _last(macd_hist)
    macd_slope = macd_h - float(macd_hist.iloc[-4]) if len(macd_hist) > 4 else 0.0

    # --- factores direccionales (-1..+1) ---
    atr_safe = atr_last if (np.isfinite(atr_last) and atr_last > 0) else 0.0
    trend_dist = (price - _last(e50)) / atr_safe if atr_safe > 0 else 0.0
    f_trend = _clamp(0.55 * _clamp(trend_dist) + 0.45 * _clamp((_last(e20) - _last(e50)) / atr_safe if atr_safe > 0 else 0.0))
    if dmp > dmn * 1.15:
        f_trend = _clamp(f_trend + 0.15)
    elif dmn > dmp * 1.15:
        f_trend = _clamp(f_trend - 0.15)

    hist_scale = float(macd_hist.abs().rolling(50).mean().iloc[-1] or 0.0)
    f_macd = _clamp((macd_h / hist_scale) * 0.7 + (macd_slope / hist_scale) * 0.3) if hist_scale > 0 else 0.0

    # RSI: en tendencia alcista manda 45-68; sobrecompra extrema penaliza el largo
    if rsi_v >= 72:
        f_rsi = -0.35
    elif rsi_v <= 28:
        f_rsi = 0.35
    else:
        f_rsi = _clamp((rsi_v - 50.0) / 22.0)
    if f_trend > 0.3 and rsi_v > 70:
        f_rsi = min(f_rsi, 0.1)

    pb = float(pct_b.iloc[-1])
    f_bb = _clamp((pb - 0.5) * 1.6)
    if float(bb_width.iloc[-1]) < float(bb_width.rolling(50).quantile(0.2).iloc[-1] or 0):
        f_bb *= 0.5  # bandas estrechas: ruptura aún no confirmada

    f_stoch = _clamp((_last(stk) - 50.0) / 35.0)
    cross = float(stk.iloc[-1] - stk.iloc[-2]) if len(stk) > 2 else 0.0
    f_stoch = _clamp(f_stoch + _clamp(cross / 40.0) * 0.3)

    f_roc = _clamp(roc / 1.5)  # % en 10 velas

    body = close.iloc[-1] - open_.iloc[-1]
    rng = float(high.iloc[-1] - low.iloc[-1]) or 1e-9
    f_vela = _clamp((body / rng) * 1.2)
    # rechazo: mecha contraria larga en extremo de rango
    upper_wick = (high.iloc[-1] - max(close.iloc[-1], open_.iloc[-1])) / rng
    lower_wick = (min(close.iloc[-1], open_.iloc[-1]) - low.iloc[-1]) / rng
    if pb > 0.85 and upper_wick > 0.35:
        f_rechazo = -0.7
    elif pb < 0.15 and lower_wick > 0.35:
        f_rechazo = 0.7
    elif body > 0 and rng > 0 and (close.iloc[-1] > close.iloc[-2] and open_.iloc[-1] < open_.iloc[-2]):
        f_rechazo = 0.35
    elif body < 0 and (close.iloc[-1] < close.iloc[-2] and open_.iloc[-1] > open_.iloc[-2]):
        f_rechazo = -0.35
    else:
        f_rechazo = _clamp((body / rng) * 0.6)

    # --- confirmación de volumen (v154): la vela de señal debe traer volumen ---
    try:
        _vol = df["Volume"].astype(float) if "Volume" in df.columns else pd.Series(dtype=float)
        _v_last = _last(_vol)
        _v_avg = float(_vol.rolling(20).mean().iloc[-1] or 0.0) if len(_vol) >= 20 else 0.0
        _v_ratio = (_v_last / _v_avg) if _v_avg > 0 else 1.0
    except Exception:
        _v_ratio = 1.0
    f_volumen = _clamp(max(0.0, (_v_ratio - 1.0) * 1.2)) * (1.0 if body >= 0 else -1.0)

    # --- divergencia RSI regular (v154): precio marca extremo nuevo, RSI no acompaña ---
    f_div = 0.0
    try:
        _seg_c = close.iloc[-40:]
        _seg_r = rsi_s.iloc[-40:]

        def _pivots(_arr, _kind):
            _idx = []
            _a = _arr.values
            for _i in range(2, len(_a) - 2):
                if _kind == "lo" and _a[_i] <= _a[_i - 1] and _a[_i] <= _a[_i + 1] and _a[_i] <= _a[_i - 2] and _a[_i] <= _a[_i + 2]:
                    _idx.append(_i)
                elif _kind == "hi" and _a[_i] >= _a[_i - 1] and _a[_i] >= _a[_i + 1] and _a[_i] >= _a[_i - 2] and _a[_i] >= _a[_i + 2]:
                    _idx.append(_i)
            return _idx

        _lo_p = _pivots(_seg_c, "lo")
        _hi_p = _pivots(_seg_c, "hi")
        if len(_lo_p) >= 2:
            _a, _b = _lo_p[-2], _lo_p[-1]
            if _seg_c.iloc[_b] < _seg_c.iloc[_a] and _seg_r.iloc[_b] > _seg_r.iloc[_a]:
                f_div = 0.6  # divergencia alcista: el suelo pierde fuerza vendedora
        if len(_hi_p) >= 2 and f_div == 0.0:
            _a, _b = _hi_p[-2], _hi_p[-1]
            if _seg_c.iloc[_b] > _seg_c.iloc[_a] and _seg_r.iloc[_b] < _seg_r.iloc[_a]:
                f_div = -0.6  # divergencia bajista
    except Exception:
        f_div = 0.0

    factors = {"tendencia": f_trend, "macd": f_macd, "rsi": f_rsi, "bollinger": f_bb,
               "stoch": f_stoch, "roc": f_roc, "vela": f_vela, "rechazo": f_rechazo,
               "volumen": f_volumen, "divergencia": f_div}
    key = STRATEGY_KEYS.get(strategy_name, "auto")
    weights = _WEIGHTS.get(key, _WEIGHTS["auto"])
    wsum = sum(weights.values()) or 1.0
    score_signed = sum(factors[k] * weights.get(k, 0.0) for k in factors) / wsum
    agreement = sum(w for k, w in weights.items() if (factors.get(k, 0.0) > 0.08) == (score_signed > 0) and abs(factors.get(k, 0.0)) > 0.08) / wsum

    # alineación temporalidad superior (veto suave)
    htf_note = ""
    if df_htf is not None and len(df_htf) >= 55:
        try:
            c2 = sanitize_ohlcv(df_htf)["Close"].astype(float)
            htf_dir = 1.0 if c2.iloc[-1] > ema(c2, 50).iloc[-1] else -1.0
            if htf_dir * score_signed < 0:
                score_signed *= 0.55
                htf_note = " · HTF en contra (castigo)"
            else:
                score_signed = _clamp(score_signed * 1.12)
                htf_note = " · HTF a favor"
        except Exception:
            pass

    # --- régimen: no operar en serrucho ni volatilidad extrema ---
    reasons: list[str] = []
    regime_ok = True
    if adx_v < 16 and chop > 56:
        regime_ok = False; reasons.append(f"serrucho (ADX {adx_v:.0f}, chop {chop:.0f})")
    elif chop >= 61.8:
        regime_ok = False; reasons.append(f"rango lateral (chop {chop:.0f})")
    if atr_hist is not None and not (isinstance(atr_hist, float) and np.isnan(atr_hist)) and atr_hist > 0.95:
        regime_ok = False; reasons.append("volatilidad extrema")

    score = abs(score_signed)
    out["factors"] = {k: round(float(v), 3) for k, v in factors.items()}
    out["score"] = round(float(score * 100), 1)
    out["regime"] = f"ADX {adx_v:.0f} · chop {chop:.0f} · ATR {atr_pct:.2f}%"
    top = sorted(factors.items(), key=lambda kv: -abs(kv[1]))[:3]
    top_txt = ", ".join(f"{k} {v:+.2f}" for k, v in top)
    base = f"Score {score*100:.0f}/100 · acuerdo {agreement*100:.0f}% · RSI {rsi_v:.0f} · {top_txt}{htf_note}"

    if not regime_ok:
        out["detail"] = f"ESPERAR · {base} · No operar: {'; '.join(reasons)}"
        return out
    if score < (MIN_SCORE if min_score is None else min_score):
        out["detail"] = f"ESPERAR · {base} · Sin confluencia suficiente (<{int(round((MIN_SCORE if min_score is None else min_score) * 100))})"
        return out
    if agreement < MIN_AGREEMENT:
        out["detail"] = f"ESPERAR · {base} · Factores divididos (acuerdo <{MIN_AGREEMENT*100:.0f}%)"
        return out
    out["signal"] = "COMPRAR" if score_signed > 0 else "VENDER"
    out["detail"] = f"{out['signal']} · {base} · {out['regime']}"
    return out
