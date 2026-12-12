import numpy as np
import pandas as pd


def sanitize_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Limpia filas con NaN/inf, precios <= 0 y corrige High/Low invertidos."""
    if df is None or df.empty:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    out = df.copy()
    for col in ("Open", "High", "Low", "Close", "Volume"):
        if col not in out.columns:
            out[col] = 0.0 if col == "Volume" else out.get("Close", 0.0)
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.replace([np.inf, -np.inf], np.nan)
    out = out.dropna(subset=["Close"])
    out = out[out["Close"] > 0]
    if out.empty:
        return out
    out["Open"] = out["Open"].fillna(out["Close"])
    out["High"] = out[["High", "Open", "Close"]].max(axis=1)
    out["Low"] = out[["Low", "Open", "Close"]].min(axis=1)
    out["Volume"] = out["Volume"].fillna(0.0).clip(lower=0.0)
    return out


def ema(close: pd.Series, length: int = 20) -> pd.Series:
    return close.astype(float).ewm(span=max(1, int(length)), adjust=False).mean()


def rsi(close: pd.Series, length: int = 14) -> pd.Series:
    c = close.astype(float)
    delta = c.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / length, min_periods=1, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / length, min_periods=1, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    out = 100.0 - (100.0 / (1.0 + rs))
    out = np.where((avg_loss == 0) & (avg_gain > 0), 100.0, out)
    out = np.where((avg_loss == 0) & (avg_gain == 0), 50.0, out)
    return pd.Series(out, index=c.index).fillna(50.0)


def bbands(close: pd.Series, length: int = 20, std: float = 2.0) -> pd.DataFrame:
    c = close.astype(float)
    mid = c.rolling(length, min_periods=1).mean()
    sd = c.rolling(length, min_periods=1).std(ddof=0).fillna(0.0)
    upper = mid + std * sd
    lower = mid - std * sd
    return pd.DataFrame(
        {
            f"BBL_{length}_{std}": lower,
            f"BBM_{length}_{std}": mid,
            f"BBU_{length}_{std}": upper,
        },
        index=c.index,
    )


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    c = close.astype(float)
    ema_fast = ema(c, length=fast)
    ema_slow = ema(c, length=slow)
    macd_line = ema_fast - ema_slow
    sig_line = macd_line.ewm(span=signal, adjust=False).mean()
    hist = macd_line - sig_line
    return pd.DataFrame(
        {
            f"MACD_{fast}_{slow}_{signal}": macd_line,
            f"MACDh_{fast}_{slow}_{signal}": hist,
            f"MACDs_{fast}_{slow}_{signal}": sig_line,
        },
        index=c.index,
    )


def atr(high: pd.Series, low: pd.Series, close: pd.Series, length: int = 14) -> pd.Series:
    h = high.astype(float)
    l = low.astype(float)
    c = close.astype(float)
    prev_close = c.shift(1).fillna(c)
    tr = pd.concat(
        [
            (h - l).abs(),
            (h - prev_close).abs(),
            (l - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / length, min_periods=1, adjust=False).mean().fillna(0.0)


def stoch(high: pd.Series, low: pd.Series, close: pd.Series, k: int = 5, d: int = 3) -> pd.DataFrame:
    lowest = low.astype(float).rolling(k, min_periods=1).min()
    highest = high.astype(float).rolling(k, min_periods=1).max()
    denom = (highest - lowest).replace(0.0, np.nan)
    k_val = (100.0 * (close.astype(float) - lowest) / denom).fillna(50.0)
    d_val = k_val.rolling(d, min_periods=1).mean().fillna(50.0)
    return pd.DataFrame({f"STOCHk_{k}_{d}": k_val, f"STOCHd_{k}_{d}": d_val}, index=close.index)


def adx(high: pd.Series, low: pd.Series, close: pd.Series, length: int = 14) -> pd.DataFrame:
    h = high.astype(float)
    l = low.astype(float)
    c = close.astype(float)
    up_move = h.diff().fillna(0.0)
    down_move = (-l.diff()).fillna(0.0)
    plus_dm = pd.Series(np.where((up_move > down_move) & (up_move > 0), up_move, 0.0), index=c.index)
    minus_dm = pd.Series(np.where((down_move > up_move) & (down_move > 0), down_move, 0.0), index=c.index)
    atr_s = atr(h, l, c, length=length).replace(0.0, np.nan)
    plus_di = (100.0 * plus_dm.ewm(alpha=1.0 / length, min_periods=1, adjust=False).mean() / atr_s).fillna(0.0)
    minus_di = (100.0 * minus_dm.ewm(alpha=1.0 / length, min_periods=1, adjust=False).mean() / atr_s).fillna(0.0)
    di_sum = (plus_di + minus_di).replace(0.0, np.nan)
    dx = (100.0 * (plus_di - minus_di).abs() / di_sum).fillna(0.0)
    adx_s = dx.ewm(alpha=1.0 / length, min_periods=1, adjust=False).mean().fillna(20.0)
    return pd.DataFrame(
        {f"ADX_{length}": adx_s, f"DMP_{length}": plus_di, f"DMN_{length}": minus_di},
        index=c.index,
    )
