import ccxt
import pandas as pd
import yfinance as yf


_BINANCE_TIMEFRAMES = {
    "1m", "3m", "5m", "15m", "30m",
    "1h", "2h", "4h", "6h", "8h", "12h",
    "1d", "3d", "1w", "1M",
}


def _resample_ohlcv(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    return df.resample(rule).agg(
        {
            "Open": "first",
            "High": "max",
            "Low": "min",
            "Close": "last",
            "Volume": "sum",
        }
    ).dropna()


def load_market_data(ticker: str = "BTC-USD", period: str = "2y", interval: str = "1d") -> pd.DataFrame:
    """
    Descarga datos OHLCV reales priorizando Binance (Spot y Futuros USDT-M) con respaldo automático
    a KuCoin / Bybit / OKX y Yahoo Finance para activos tradicionales.
    Soporta todas las temporalidades de Binance: 1m, 3m, 5m, 15m, 30m, 1h, 2h, 4h, 6h, 8h, 12h, 1d, 3d, 1w, 1M.
    """
    tf = interval if interval in _BINANCE_TIMEFRAMES else "1d"

    if "/" in ticker:
        is_futures = ":" in ticker
        exchange_order = (
            ["binanceusdm", "kucoinfutures", "bybit", "okx"]
            if is_futures
            else ["binance", "kucoin", "bybit", "okx"]
        )
        base_sym = ticker.split(":")[0]
        for ex_id in exchange_order:
            try:
                ex_class = getattr(ccxt, ex_id)
                ex = ex_class({"enableRateLimit": True, "timeout": 8000})
                sym_try = ticker if (is_futures and ex_id in {"binanceusdm", "kucoinfutures", "bybit", "okx"}) else base_sym
                ohlcv = ex.fetch_ohlcv(sym_try, timeframe=tf, limit=500)
                if not ohlcv:
                    continue
                df = pd.DataFrame(ohlcv, columns=["Timestamp", "Open", "High", "Low", "Close", "Volume"])
                df["Timestamp"] = pd.to_datetime(df["Timestamp"], unit="ms")
                df = df.set_index("Timestamp").dropna()
                if not df.empty:
                    return df
            except Exception:
                continue

        # Respaldo automático a Yahoo Finance si todos los exchanges CCXT fallan
        ticker = base_sym.replace("/USDT", "-USD").replace("/USD", "-USD")

    # Mapeo y remuestreo inteligente para todas las temporalidades en Yahoo Finance
    yf_interval = tf
    resample_rule = None
    effective_period = period

    if tf == "1m":
        effective_period = "5d"
    elif tf == "3m":
        yf_interval = "1m"
        resample_rule = "3min"
        effective_period = "5d"
    elif tf in ("5m", "15m", "30m"):
        effective_period = "60d" if period in ("1y", "2y", "3y") else period
    elif tf in ("1h", "2h", "4h", "6h", "8h", "12h"):
        yf_interval = "1h"
        if tf != "1h":
            resample_rule = tf
        effective_period = "730d" if period in ("2y", "3y") else period
    elif tf == "3d":
        yf_interval = "1d"
        resample_rule = "3D"
    elif tf == "1w":
        yf_interval = "1wk"
    elif tf == "1M":
        yf_interval = "1mo"

    df = yf.download(ticker, period=effective_period, interval=yf_interval, progress=False, auto_adjust=True)
    if df.empty:
        raise ValueError(f"No se pudieron descargar datos para {ticker}.")

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df = df[["Open", "High", "Low", "Close", "Volume"]].dropna().copy()
    df.index = pd.to_datetime(df.index)
    if resample_rule:
        df = _resample_ohlcv(df, resample_rule)
    return df


def load_resampled_intraday(ticker: str, tf_label: str) -> pd.DataFrame:
    """
    Descarga velas de 1 minuto (o 5m/1h) y las remuestrea exactamente a:
    1min, 2min, 3min, 4min, 5min, 10min, 15min o 1hr.
    """
    if tf_label == "1hr":
        return load_market_data(ticker=ticker, period="60d", interval="1h")

    base_df = load_market_data(ticker=ticker, period="5d", interval="1m")
    if tf_label == "1min":
        return base_df

    rule_map = {
        "2min": "2min",
        "3min": "3min",
        "4min": "4min",
        "5min": "5min",
        "10min": "10min",
        "15min": "15min",
    }
    rule = rule_map.get(tf_label, "1min")
    return _resample_ohlcv(base_df, rule)


def list_all_crypto_pairs(futures: bool = False) -> list[str]:
    """Obtiene todas las monedas disponibles en Binance (Spot y Futuros USDT-M) con respaldo automático."""
    exchange_order = ["binanceusdm", "kucoinfutures", "bybit"] if futures else ["binance", "kucoin", "bybit"]
    priority = [
        "BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT",
        "DOGE/USDT", "ADA/USDT", "AVAX/USDT", "LINK/USDT", "SUI/USDT",
        "PEPE/USDT", "TON/USDT", "TRX/USDT", "DOT/USDT", "NEAR/USDT",
    ]
    for ex_id in exchange_order:
        try:
            ex = getattr(ccxt, ex_id)({"enableRateLimit": True, "timeout": 8000})
            markets = ex.load_markets()
            pairs = [
                sym for sym, info in markets.items()
                if info.get("active", True) and ("/USDT" in sym)
            ]
            if pairs:
                prio_set = []
                for p in priority:
                    p_fut = f"{p}:USDT" if (futures and any(":USDT" in s for s in pairs)) else p
                    if p_fut in pairs and p_fut not in prio_set:
                        prio_set.append(p_fut)
                    elif p in pairs and p not in prio_set:
                        prio_set.append(p)
                rest = sorted(s for s in pairs if s not in prio_set)
                return prio_set + rest
        except Exception:
            continue
    return []
