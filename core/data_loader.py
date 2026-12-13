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



def _fetch_binance_vision_klines(base_sym: str, tf: str, limit: int = 300) -> pd.DataFrame | None:
    """Descarga velas reales de Binance desde data-api.binance.vision (funciona en servidores US como Streamlit Cloud)."""
    import requests
    sym_pair = base_sym.replace("/USDT", "USDT").replace("/USD", "USDT").replace("/", "").upper()
    for host in ("https://data-api.binance.vision", "https://api.binance.com"):
        try:
            r = requests.get(
                f"{host}/api/v3/klines",
                params={"symbol": sym_pair, "interval": tf, "limit": limit},
                timeout=3.0,
            )
            if r.status_code == 200:
                rows = r.json()
                if isinstance(rows, list) and rows:
                    df = pd.DataFrame(
                        [
                            {
                                "Timestamp": int(x[0]),
                                "Open": float(x[1]),
                                "High": float(x[2]),
                                "Low": float(x[3]),
                                "Close": float(x[4]),
                                "Volume": float(x[5]),
                            }
                            for x in rows
                        ]
                    )
                    df["Timestamp"] = pd.to_datetime(df["Timestamp"], unit="ms")
                    df = df.set_index("Timestamp").dropna()
                    if not df.empty:
                        return df
        except Exception:
            continue
    return None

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
            ["binanceusdm", "okx", "gate", "kucoinfutures", "bybit"]
            if is_futures
            else ["binance", "okx", "gate", "mexc", "kucoin", "bybit"]
        )
        cached_ex = _WORKING_EXCHANGE.get(mode_key)
        exchange_order = ([cached_ex] + [e for e in base_order if e != cached_ex]) if cached_ex else base_order
        base_sym = ticker.split(":")[0]
        if not is_futures:
            bv_df = _fetch_binance_vision_klines(base_sym, tf, limit=300)
            if bv_df is not None:
                return bv_df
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
    """Obtiene precio exacto en tiempo real desde Binance Vision/Spot/Futuros, Gate.io, OKX, MEXC y Bybit (compatible con Streamlit Cloud US)."""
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

    # 1. Binance Spot via data-api.binance.vision (no bloqueado en US/Streamlit Cloud) y api.binance.com
    for host in ("https://data-api.binance.vision", "https://api.binance.com"):
        if out["spot_price"] is not None:
            break
        try:
            r = requests.get(f"{host}/api/v3/ticker/24hr?symbol={pair}", timeout=2.5)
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

    # 2. Binance Futures USDT-M (funciona en PC local / regiones no bloqueadas)
    try:
        r = requests.get(f"https://fapi.binance.com/fapi/v1/ticker/24hr?symbol={pair}", timeout=2.2)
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
        r = requests.get(f"https://fapi.binance.com/fapi/v1/premiumIndex?symbol={pair}", timeout=2.2)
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
        r = requests.get(f"https://fapi.binance.com/fapi/v1/openInterest?symbol={pair}", timeout=2.2)
        if r.status_code == 200:
            d = r.json()
            oi = float(d.get("openInterest") or 0)
            if oi > 0:
                out["open_interest"] = oi
    except Exception:
        pass

    # 3. Gate.io Futures/Spot (funciona desde Streamlit Cloud US y lista tokens nuevos como ICNT)
    if out["futures_price"] is None:
        try:
            r = requests.get(f"https://api.gateio.ws/api/v4/futures/usdt/tickers?contract={sym}_USDT", timeout=2.5)
            if r.status_code == 200:
                lst = r.json()
                if isinstance(lst, list) and lst:
                    it = lst[0]
                    fp = float(it.get("last") or 0)
                    if fp > 0:
                        out["futures_price"] = fp
                        if it.get("funding_rate") and out["funding_rate_pct"] is None:
                            out["funding_rate_pct"] = float(it["funding_rate"]) * 100.0
                        if it.get("change_percentage") and out["chg_24h"] is None:
                            out["chg_24h"] = float(it["change_percentage"])
                        if it.get("volume_24h_quote") and out["volume_24h"] is None:
                            out["volume_24h"] = float(it["volume_24h_quote"])
                        out["exchange"] = out["exchange"] or "Gate.io Futuros"
        except Exception:
            pass

    if out["spot_price"] is None:
        try:
            r = requests.get(f"https://api.gateio.ws/api/v4/spot/tickers?currency_pair={sym}_USDT", timeout=2.5)
            if r.status_code == 200:
                lst = r.json()
                if isinstance(lst, list) and lst:
                    it = lst[0]
                    sp = float(it.get("last") or 0)
                    if sp > 0:
                        out["spot_price"] = sp
                        if it.get("change_percentage") and out["chg_24h"] is None:
                            out["chg_24h"] = float(it["change_percentage"])
                        if it.get("quote_volume") and out["volume_24h"] is None:
                            out["volume_24h"] = float(it["quote_volume"])
                        out["exchange"] = out["exchange"] or "Gate.io Spot"
        except Exception:
            pass

    # 4. OKX Futures/Spot & MEXC (también accesibles desde US)
    if out["spot_price"] is None and out["futures_price"] is None:
        for inst, is_fut in ((f"{sym}-USDT-SWAP", True), (f"{sym}-USDT", False)):
            try:
                r = requests.get(f"https://www.okx.com/api/v5/market/ticker?instId={inst}", timeout=2.5)
                if r.status_code == 200:
                    data_okx = r.json().get("data") or []
                    if data_okx:
                        it = data_okx[0]
                        lp = float(it.get("last") or 0)
                        if lp > 0:
                            if is_fut:
                                out["futures_price"] = lp
                            else:
                                out["spot_price"] = lp
                            open24 = float(it.get("open24h") or 0)
                            if open24 > 0 and out["chg_24h"] is None:
                                out["chg_24h"] = ((lp / open24) - 1.0) * 100.0
                            out["exchange"] = out["exchange"] or ("OKX Futuros" if is_fut else "OKX Spot")
            except Exception:
                continue

    if out["spot_price"] is None and out["futures_price"] is None:
        try:
            r = requests.get(f"https://api.mexc.com/api/v3/ticker/24hr?symbol={pair}", timeout=2.5)
            if r.status_code == 200:
                d = r.json()
                p = float(d.get("lastPrice") or 0)
                if p > 0:
                    out["spot_price"] = p
                    out["chg_24h"] = float(d.get("priceChangePercent") or 0)
                    out["exchange"] = "MEXC Spot"
        except Exception:
            pass

    if out["spot_price"] is None and out["futures_price"] is None:
        return None
    return out
