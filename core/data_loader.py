import re
import ccxt
import pandas as pd
import yfinance as yf


_BINANCE_TIMEFRAMES = {
    "1m", "3m", "5m", "15m", "30m",
    "1h", "2h", "4h", "6h", "8h", "12h",
    "1d", "3d", "1w", "1M",
}

_FALLBACK_SPOT_PAIRS = [
    "BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT",
    "DOGE/USDT", "ADA/USDT", "AVAX/USDT", "LINK/USDT", "SUI/USDT",
    "PEPE/USDT", "TON/USDT", "TRX/USDT", "DOT/USDT", "NEAR/USDT",
    "LTC/USDT", "BCH/USDT", "UNI/USDT", "APT/USDT", "ARB/USDT",
]

_FALLBACK_FUTURES_PAIRS = [f"{p}:USDT" for p in _FALLBACK_SPOT_PAIRS]

_WORKING_EXCHANGE: dict[str, str | None] = {"spot": None, "futures": None}
_WORKING_PAIRS_EXCHANGE: dict[str, str | None] = {"spot": None, "futures": None}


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
        mode_key = "futures" if is_futures else "spot"
        base_order = (
            ["binanceusdm", "bybit", "okx", "kucoinfutures"]
            if is_futures
            else ["binance", "bybit", "okx", "kucoin"]
        )
        cached_ex = _WORKING_EXCHANGE.get(mode_key)
        exchange_order = ([cached_ex] + [e for e in base_order if e != cached_ex]) if cached_ex else base_order
        base_sym = ticker.split(":")[0]
        for ex_id in exchange_order:
            try:
                ex_class = getattr(ccxt, ex_id)
                ex = ex_class({"enableRateLimit": True, "timeout": 1500})
                sym_try = ticker if (is_futures and ex_id in {"binanceusdm", "kucoinfutures", "bybit", "okx"}) else base_sym
                ohlcv = ex.fetch_ohlcv(sym_try, timeframe=tf, limit=300)
                if not ohlcv:
                    continue
                df = pd.DataFrame(ohlcv, columns=["Timestamp", "Open", "High", "Low", "Close", "Volume"])
                df["Timestamp"] = pd.to_datetime(df["Timestamp"], unit="ms")
                df = df.set_index("Timestamp").dropna()
                if not df.empty:
                    _WORKING_EXCHANGE[mode_key] = ex_id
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
    Descarga velas intradía (1m/5m/15m/1h) con respaldo automático para fines de semana
    y las remuestrea exactamente a 1min, 2min, 3min, 4min, 5min, 10min, 15min o 1hr.
    """
    if tf_label == "1hr":
        for p_try, i_try in [("60d", "1h"), ("1y", "1d")]:
            try:
                df = load_market_data(ticker=ticker, period=p_try, interval=i_try)
                if not df.empty:
                    return df
            except Exception:
                continue

    rule_map = {
        "1min": None,
        "2min": "2min",
        "3min": "3min",
        "4min": "4min",
        "5min": "5min",
        "10min": "10min",
        "15min": "15min",
    }
    rule = rule_map.get(tf_label)

    # Intento 1: 1m real (más preciso)
    for p_try, i_try in [("5d", "1m"), ("30d", "5m"), ("60d", "15m"), ("60d", "1h"), ("6mo", "1d")]:
        try:
            base_df = load_market_data(ticker=ticker, period=p_try, interval=i_try)
            if base_df is not None and not base_df.empty:
                if i_try == "1m" and rule:
                    res = _resample_ohlcv(base_df, rule)
                    if not res.empty and len(res) >= 20:
                        return res
                return base_df
        except Exception:
            continue

    raise ValueError(f"No se pudieron descargar velas para {ticker} ({tf_label}).")


def list_all_crypto_pairs(futures: bool = False) -> list[str]:
    """Obtiene pares en Binance/KuCoin/Bybit con timeout rápido y respaldo instantáneo."""
    mode_key = "futures" if futures else "spot"
    base_order = ["binanceusdm", "bybit", "kucoinfutures"] if futures else ["binance", "bybit", "kucoin"]
    cached_ex = _WORKING_PAIRS_EXCHANGE.get(mode_key)
    exchange_order = ([cached_ex] + [e for e in base_order if e != cached_ex]) if cached_ex else base_order
    priority = [
        "BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT",
        "DOGE/USDT", "ADA/USDT", "AVAX/USDT", "LINK/USDT", "SUI/USDT",
        "PEPE/USDT", "TON/USDT", "TRX/USDT", "DOT/USDT", "NEAR/USDT",
    ]
    for ex_id in exchange_order:
        try:
            ex = getattr(ccxt, ex_id)({"enableRateLimit": True, "timeout": 1500})
            markets = ex.load_markets()
            pairs = [
                sym for sym, info in markets.items()
                if info.get("active", True) and ("/USDT" in sym)
            ]
            if pairs:
                _WORKING_PAIRS_EXCHANGE[mode_key] = ex_id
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
    return _FALLBACK_FUTURES_PAIRS if futures else _FALLBACK_SPOT_PAIRS


def fetch_binance_live_snapshot(symbol_base: str) -> dict | None:
    """Obtiene precio exacto en tiempo real desde Binance Spot y Binance Futuros (con respaldo Bybit/OKX)."""
    import requests

    sym = re.sub(r"[^A-Z0-9]", "", (symbol_base or "").upper())
    if not sym:
        return None
    pair = f"{sym}USDT"
    out: dict = {
        "symbol": sym,
        "pair": f"{sym}/USDT",
        "spot_price": None,
        "futures_price": None,
        "mark_price": None,
        "chg_24h": None,
        "volume_24h": None,
        "funding_rate_pct": None,
        "open_interest": None,
        "exchange": None,
    }

    # 1. Binance Spot 24h
    try:
        r = requests.get(f"https://api.binance.com/api/v3/ticker/24hr?symbol={pair}", timeout=2.5)
        if r.status_code == 200:
            d = r.json()
            p = float(d.get("lastPrice") or 0)
            if p > 0:
                out["spot_price"] = p
                out["chg_24h"] = float(d.get("priceChangePercent") or 0)
                out["volume_24h"] = float(d.get("quoteVolume") or 0)
                out["exchange"] = "Binance Spot"
    except Exception:
        pass

    # 2. Binance Futures USDT-M (24hr + premiumIndex + Open Interest)
    try:
        r = requests.get(f"https://fapi.binance.com/fapi/v1/ticker/24hr?symbol={pair}", timeout=2.5)
        if r.status_code == 200:
            d = r.json()
            fp = float(d.get("lastPrice") or 0)
            if fp > 0:
                out["futures_price"] = fp
                if out["chg_24h"] is None:
                    out["chg_24h"] = float(d.get("priceChangePercent") or 0)
                if out["volume_24h"] is None:
                    out["volume_24h"] = float(d.get("quoteVolume") or 0)
                out["exchange"] = "Binance Spot + Futuros" if out["spot_price"] else "Binance Futuros"
    except Exception:
        pass

    try:
        r = requests.get(f"https://fapi.binance.com/fapi/v1/premiumIndex?symbol={pair}", timeout=2.5)
        if r.status_code == 200:
            d = r.json()
            mp = float(d.get("markPrice") or 0)
            fr = float(d.get("lastFundingRate") or 0) * 100.0
            if mp > 0:
                out["mark_price"] = mp
                out["funding_rate_pct"] = fr
                if out["futures_price"] is None:
                    out["futures_price"] = mp
                    out["exchange"] = out["exchange"] or "Binance Futuros"
    except Exception:
        pass

    try:
        r = requests.get(f"https://fapi.binance.com/fapi/v1/openInterest?symbol={pair}", timeout=2.5)
        if r.status_code == 200:
            d = r.json()
            oi = float(d.get("openInterest") or 0)
            if oi > 0:
                out["open_interest"] = oi
    except Exception:
        pass

    # 3. Respaldo Bybit Spot / Linear si Binance no devolvió precio (ej. IP restringida o listado en Bybit)
    if out["spot_price"] is None and out["futures_price"] is None:
        for cat in ("linear", "spot"):
            try:
                r = requests.get(f"https://api.bybit.com/v5/market/tickers?category={cat}&symbol={pair}", timeout=2.5)
                if r.status_code == 200:
                    lst = (r.json().get("result") or {}).get("list") or []
                    if lst:
                        it = lst[0]
                        lp = float(it.get("lastPrice") or 0)
                        if lp > 0:
                            if cat == "linear":
                                out["futures_price"] = lp
                                if it.get("fundingRate"):
                                    out["funding_rate_pct"] = float(it["fundingRate"]) * 100.0
                                if it.get("openInterest"):
                                    out["open_interest"] = float(it["openInterest"])
                            else:
                                out["spot_price"] = lp
                            if out["chg_24h"] is None and it.get("price24hPcnt"):
                                out["chg_24h"] = float(it["price24hPcnt"]) * 100.0
                            if out["volume_24h"] is None and it.get("turnover24h"):
                                out["volume_24h"] = float(it["turnover24h"])
                            out["exchange"] = f"Bybit ({cat})"
            except Exception:
                continue

    if out["spot_price"] is None and out["futures_price"] is None:
        return None
    return out
