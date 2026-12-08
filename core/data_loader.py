import ccxt
import pandas as pd
import yfinance as yf


def load_market_data(ticker: str = "BTC-USD", period: str = "2y", interval: str = "1d") -> pd.DataFrame:
    """
    Descarga datos OHLCV reales.
    - Si el ticker contiene '/' (ej. BTC/USDT o BTC/USDT:USDT), usa CCXT en tiempo real.
    - Si no, usa Yahoo Finance (acciones, forex, índices, futuros tradicionales y cripto).
    """
    if "/" in ticker:
        exchange_id = "kucoinfutures" if ":" in ticker else "kucoin"
        try:
            ex_class = getattr(ccxt, exchange_id)
            ex = ex_class({"enableRateLimit": True})
            tf_map = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1h", "1d": "1d"}
            tf = tf_map.get(interval, "1d")
            ohlcv = ex.fetch_ohlcv(ticker, timeframe=tf, limit=500)
            if not ohlcv:
                raise ValueError(f"Sin velas para {ticker} en {exchange_id}.")
            df = pd.DataFrame(ohlcv, columns=["Timestamp", "Open", "High", "Low", "Close", "Volume"])
            df["Timestamp"] = pd.to_datetime(df["Timestamp"], unit="ms")
            df = df.set_index("Timestamp").dropna()
            return df
        except Exception:
            yf_ticker = ticker.split(":")[0].replace("/USDT", "-USD").replace("/USD", "-USD")
            ticker = yf_ticker

    effective_period = period
    if interval == "1m":
        effective_period = "5d"
    elif interval in ("5m", "15m") and period in ("1y", "2y", "3y"):
        effective_period = "60d"
    elif interval == "1h" and period in ("2y", "3y"):
        effective_period = "730d"

    df = yf.download(ticker, period=effective_period, interval=interval, progress=False, auto_adjust=True)
    if df.empty:
        raise ValueError(f"No se pudieron descargar datos para {ticker}.")

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df = df[["Open", "High", "Low", "Close", "Volume"]].dropna().copy()
    df.index = pd.to_datetime(df.index)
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
    res = base_df.resample(rule).agg(
        {
            "Open": "first",
            "High": "max",
            "Low": "min",
            "Close": "last",
            "Volume": "sum",
        }
    ).dropna()
    return res


def list_all_crypto_pairs(futures: bool = False) -> list[str]:
    """Obtiene todas las monedas disponibles en tiempo real desde CCXT."""
    try:
        ex = ccxt.kucoinfutures() if futures else ccxt.kucoin()
        markets = ex.load_markets()
        pairs = [sym for sym, info in markets.items() if info.get("active", True) and ("/USDT" in sym)]
        return sorted(pairs)
    except Exception:
        return []
