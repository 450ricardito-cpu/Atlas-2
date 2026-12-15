from __future__ import annotations

import ast
import html
import io
import json
import os
import math
import operator
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from core.memory import add_memory, get_memory_context_text, get_video_knowledge_summary
from core.supabase_store import is_supabase_configured, sb_insert, sb_select
try:
    from core.data_loader import fetch_binance_live_snapshot, load_market_data
except Exception:
    load_market_data = None  # type: ignore[assignment]


_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
    ast.Mod: operator.mod,
}

_NOISE_PATTERNS = re.compile(
    r"(accept\s+all\s+cookies|cookie\s+policy|pol[íi]tica\s+de\s+cookies|pol[íi]tica\s+de\s+privacidad|"
    r"manage\s+preferences|consent\s+settings|enable\s+javascript|please\s+turn\s+javascript|"
    r"cloudflare|access\s+denied|403\s+forbidden|captcha|suscr[íi]bete\s+a\s+nuestro|"
    r"iniciar\s+sesi[óo]n\s+para\s+continuar|skip\s+to\s+main\s+content|all\s+rights\s+reserved|"
    r"todos\s+los\s+derechos\s+reservados|we\s+value\s+your\s+privacy)",
    re.IGNORECASE,
)

# Mapa de activos reales para detección automática desde lenguaje natural
_ASSET_ALIASES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\b(bitcoin|btc|btcusd|btc/usd)\b", re.I), "BTC-USD", "Bitcoin (BTC/USD)"),
    (re.compile(r"\b(ethereum|eth|ethusd|eth/usd)\b", re.I), "ETH-USD", "Ethereum (ETH/USD)"),
    (re.compile(r"\b(solana|solusd|sol/usd)\b", re.I), "SOL-USD", "Solana (SOL/USD)"),
    (re.compile(r"\b(bnb|binance\s*coin)\b", re.I), "BNB-USD", "BNB (BNB/USD)"),
    (re.compile(r"\b(xrp|ripple)\b", re.I), "XRP-USD", "XRP (XRP/USD)"),
    (re.compile(r"\b(cardano|ada)\b", re.I), "ADA-USD", "Cardano (ADA/USD)"),
    (re.compile(r"\b(dogecoin|doge)\b", re.I), "DOGE-USD", "Dogecoin (DOGE/USD)"),
    (re.compile(r"\b(avalanche|avax)\b", re.I), "AVAX-USD", "Avalanche (AVAX/USD)"),
    (re.compile(r"\b(chainlink)\b", re.I), "LINK-USD", "Chainlink (LINK/USD)"),
    (re.compile(r"\b(oro|gold|xauusd|xau/usd|xau)\b", re.I), "GC=F", "Oro Futuros (GC=F / XAU)"),
    (re.compile(r"\b(plata|silver|xagusd|xag)\b", re.I), "SI=F", "Plata Futuros (SI=F / XAG)"),
    (re.compile(r"\b(petr[óo]leo|wti|crude\s*oil|brent|oil)\b", re.I), "CL=F", "Petróleo Crudo WTI (CL=F)"),
    (re.compile(r"\b(gas\s*natural|natural\s*gas)\b", re.I), "NG=F", "Gas Natural (NG=F)"),
    (re.compile(r"\b(eur/usd|eurusd|euro\s*d[óo]lar)\b", re.I), "EURUSD=X", "EUR/USD"),
    (re.compile(r"\b(gbp/usd|gbpusd|libra\s*d[óo]lar)\b", re.I), "GBPUSD=X", "GBP/USD"),
    (re.compile(r"\b(usd/jpy|usdjpy|d[óo]lar\s*yen)\b", re.I), "USDJPY=X", "USD/JPY"),
    (re.compile(r"\b(usd/mxn|usdmxn)\b", re.I), "USDMXN=X", "USD/MXN"),
    (re.compile(r"\b(dxy|[íi]ndice\s*d[óo]lar|dollar\s*index)\b", re.I), "DX-Y.NYB", "Índice Dólar (DXY)"),
    (re.compile(r"\b(nasdaq|ndx|qqq|us100|nq)\b", re.I), "QQQ", "Nasdaq-100 (QQQ / NDX)"),
    (re.compile(r"\b(s&p\s*500|sp500|spx|spy|es1!)\b", re.I), "SPY", "S&P 500 (SPY / SPX)"),
    (re.compile(r"\b(dow\s*jones|us30|dia)\b", re.I), "DIA", "Dow Jones (DIA / US30)"),
    (re.compile(r"\b(vix|[íi]ndice\s*de\s*volatilidad)\b", re.I), "^VIX", "Índice de Volatilidad (VIX)"),
    (re.compile(r"\b(us10y|bonos?\s*(a\s*)?10\s*a[ñn]os|treasury\s*10)\b", re.I), "^TNX", "Rendimiento Bono US 10Y (^TNX)"),
    (re.compile(r"\b(nvidia|nvda)\b", re.I), "NVDA", "NVIDIA (NVDA)"),
    (re.compile(r"\b(apple|aapl)\b", re.I), "AAPL", "Apple (AAPL)"),
    (re.compile(r"\b(microsoft|msft)\b", re.I), "MSFT", "Microsoft (MSFT)"),
    (re.compile(r"\b(tesla|tsla)\b", re.I), "TSLA", "Tesla (TSLA)"),
    (re.compile(r"\b(amazon|amzn)\b", re.I), "AMZN", "Amazon (AMZN)"),
    (re.compile(r"\b(google|alphabet|googl)\b", re.I), "GOOGL", "Alphabet / Google (GOOGL)"),
    (re.compile(r"\b(meta\s+platforms|facebook)\b", re.I), "META", "Meta Platforms (META)"),
    (re.compile(r"\b(amd)\b", re.I), "AMD", "AMD (AMD)"),
    (re.compile(r"\b(coinbase|coin)\b", re.I), "COIN", "Coinbase (COIN)"),
    (re.compile(r"\b(microstrategy|strategy|mstr)\b", re.I), "MSTR", "MicroStrategy (MSTR)"),
]

_TRADING_CONTEXT_RE = re.compile(
    r"\b(trading|trade|trader|mercado|mercados|precio|cotizaci[óo]n|an[áa]lisis|analiza|comprar|vender|"
    r"long|short|alcista|bajista|tendencia|soporte|resistencia|liquidez|order\s*block|fvg|bos|choch|"
    r"smc|smart\s*money|rsi|ema|macd|adx|atr|stop\s*loss|take\s*profit|apalancamiento|futuros|spot|otc|"
    r"econom[íi]a|macroeconom[íi]a|inflaci[óo]n|fed|tasas?\s*de\s*inter[ée]s|pib|gdp|cpi|ipc|nfp|"
    r"recesi[óo]n|bonos|divisas|forex|cripto|acciones|etf|riesgo|drawdown|kelly|sharpe|win\s*rate)\b",
    re.I,
)


def _eval_math_expr(expr: str) -> float | None:
    clean = expr.strip().replace("^", "**").replace("×", "*").replace("÷", "/")
    if not clean or len(clean) > 120:
        return None
    if not re.fullmatch(r"[0-9\s\.\+\-\*\/\(\)\%]+", clean):
        return None
    try:
        tree = ast.parse(clean, mode="eval")
    except Exception:
        return None

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return float(_OPS[type(node.op)](_eval(node.left), _eval(node.right)))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return float(_OPS[type(node.op)](_eval(node.operand)))
        raise ValueError("Expresión no permitida")

    try:
        return _eval(tree)
    except Exception:
        return None


def _http_get(url: str, timeout: int = 8) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        return raw.decode("utf-8", errors="ignore")


def _strip_html_to_text(raw_html: str, max_chars: int = 2400) -> str:
    cleaned = re.sub(
        r"<(script|style|noscript|svg|nav|footer|header|aside|form)[^>]*>.*?</\1>",
        " ",
        raw_html,
        flags=re.S | re.I,
    )
    cleaned = re.sub(r"<(br|p|div|li|h[1-6]|tr)[^>]*>", "\n", cleaned, flags=re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    lines: list[str] = []
    seen: set[str] = set()
    for raw_line in cleaned.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if len(line) < 35:
            continue
        if _NOISE_PATTERNS.search(line):
            continue
        key = line.lower()[:90]
        if key in seen:
            continue
        seen.add(key)
        lines.append(line)
    text = "\n".join(lines)
    return text[:max_chars]


def _compute_rsi(close: pd.Series, period: int = 14) -> float:
    delta = close.diff()
    gain = delta.clip(lower=0.0).rolling(period).mean()
    loss = (-delta.clip(upper=0.0)).rolling(period).mean()
    rs = gain / loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    val = rsi.iloc[-1]
    return float(val) if pd.notna(val) else 50.0


def _compute_adx_val(df: pd.DataFrame, period: int = 14) -> float:
    high = df["High"]
    low = df["Low"]
    close = df["Close"]
    tr = pd.concat(
        [
            high - low,
            (high - close.shift(1)).abs(),
            (low - close.shift(1)).abs(),
        ],
        axis=1,
    ).max(axis=1)
    up_move = high.diff()
    down_move = -low.diff()
    plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
    minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)
    atr = tr.rolling(period).mean().replace(0.0, np.nan)
    plus_di = 100.0 * (plus_dm.rolling(period).mean() / atr)
    minus_di = 100.0 * (minus_dm.rolling(period).mean() / atr)
    dx = (100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan))
    adx = dx.rolling(period).mean()
    val = adx.iloc[-1]
    return float(val) if pd.notna(val) else 20.0


def _compute_atr_val(df: pd.DataFrame, period: int = 14) -> float:
    high = df["High"]
    low = df["Low"]
    close = df["Close"]
    tr = pd.concat(
        [
            high - low,
            (high - close.shift(1)).abs(),
            (low - close.shift(1)).abs(),
        ],
        axis=1,
    ).max(axis=1)
    val = tr.rolling(period).mean().iloc[-1]
    return float(val) if pd.notna(val) else float(close.iloc[-1] * 0.015)


_STOPWORDS_TICKER = {
    "QUE", "COMO", "ESTA", "ESTE", "ESTO", "PARA", "CON", "POR", "UNA", "UNO", "UNOS", "LOS", "LAS",
    "DEL", "DESDE", "HACIA", "SOBRE", "ENTRE", "PERO", "SINO", "PORQUE", "CUANDO", "DONDE", "QUIEN",
    "CUAL", "HOLA", "ATLAS", "PRECIO", "VALOR", "MONEDA", "TOKEN", "CRIPTO", "CRYPTO", "SPOT",
    "FUTUROS", "FUTURES", "BINANCE", "BYBIT", "OKX", "KUCOIN", "LONG", "SHORT", "COMPRA", "VENTA",
    "ANALIZA", "ANALISIS", "ANÁLISIS", "MERCADO", "TENDENCIA", "ENTRADA", "SALIDA", "STOP", "LOSS",
    "TAKE", "PROFIT", "RSI", "ADX", "ATR", "MACD", "EMA", "SMC", "FVG", "BOS", "CHOCH", "USDT", "USD",
    "BUSD", "USDC", "HOY", "AHORA", "VIVO", "REAL", "MAS", "MÁS", "MUY", "BIEN", "MAL", "MEJOR",
    "TODO", "TODA", "TODOS", "ALGO", "NADA", "TIENE", "PUEDO", "PUEDE", "SUBIR", "BAJAR", "SUBE",
    "BAJA", "DIME", "CUANTO", "CUÁNTO", "CUESTA", "VALE", "OPERO", "OPERAR", "OPERANDO", "EJEMPLO",
    "DOLAR", "DÓLAR", "DOLARES", "DÓLARES", "EUR", "PESOS", "TIEMPO", "HORA", "DIA", "DÍA", "SEMANA",
    "DICE", "ESTOY", "ES", "SON", "HAY", "VER", "SIGUE", "SIGUEN", "DISPAREJO", "DISPAREJOS",
    "GATE", "BITGET", "MEXC", "TRADING", "AUN", "AÚN", "Y", "O", "EL", "LA", "DE", "EN", "UN",
}


def _detect_tickers_in_query(query: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    seen_tickers: set[str] = set()

    for pattern, ticker, label in _ASSET_ALIASES:
        if pattern.search(query) and ticker not in seen_tickers:
            seen_tickers.add(ticker)
            found.append((ticker, label))

    # Pares explícitos tipo ICNT/USDT, BTC/USDT, ICNTUSDT
    for m in re.finditer(r"\b([A-Za-z0-9]{2,10})(?:/USDT|USDT)\b", query, re.I):
        base = m.group(1).upper()
        if base not in _STOPWORDS_TICKER:
            tk = f"{base}/USDT"
            if tk not in seen_tickers and f"{base}-USD" not in seen_tickers:
                seen_tickers.add(tk)
                found.append((tk, f"{base} ({base}/USDT)"))

    if _TRADING_CONTEXT_RE.search(query) or len(query.split()) <= 4 or any(w in query.lower() for w in ("binance", "spot", "futuros", "moneda", "token", "cuesta", "vale", "precio", "operando", "opero", "cotiza", "como ves", "cómo ves")):
        ambiguous_trading = [
            (re.compile(r"\bsol\b", re.I), "SOL/USDT", "Solana (SOL/USDT)"),
            (re.compile(r"\blink\b", re.I), "LINK/USDT", "Chainlink (LINK/USDT)"),
            (re.compile(r"\bsui\b", re.I), "SUI/USDT", "Sui (SUI/USDT)"),
            (re.compile(r"\bmeta\b", re.I), "META", "Meta Platforms (META)"),
        ]
        for pat, tk, lbl in ambiguous_trading:
            if pat.search(query) and tk not in seen_tickers:
                seen_tickers.add(tk)
                found.append((tk, lbl))

        # Tickers con $ explícito ($NVDA, $ICNT)
        for m in re.finditer(r"\$([A-Za-z0-9]{2,10})\b", query):
            tk_raw = m.group(1).upper()
            if tk_raw not in _STOPWORDS_TICKER:
                snap = fetch_binance_live_snapshot(tk_raw)
                tk = f"{tk_raw}/USDT" if snap else tk_raw
                if tk not in seen_tickers:
                    seen_tickers.add(tk)
                    found.append((tk, f"{tk_raw} ({tk})" if snap else tk_raw))

        # Cualquier token cripto alfanumérico (ej: icnt, 0g, hype, virtual) validado contra Binance/Bybit en vivo
        if len(found) < 2:
            for m in re.finditer(r"\b([A-Za-z0-9]{2,10})\b", query):
                cand = m.group(1).upper()
                if cand in _STOPWORDS_TICKER or cand.isdigit():
                    continue
                if any(cand in s for s in seen_tickers):
                    continue
                if f"{cand}/USDT" in seen_tickers or f"{cand}-USD" in seen_tickers:
                    continue
                snap = fetch_binance_live_snapshot(cand)
                if snap:
                    tk = f"{cand}/USDT"
                    seen_tickers.add(tk)
                    found.append((tk, f"{cand} ({cand}/USDT)"))
                    if len(found) >= 2:
                        break

    return found[:2]


def _tf_bias_summary(df_tf) -> dict[str, Any] | None:
    try:
        if df_tf is None or df_tf.empty or len(df_tf) < 22:
            return None
        c = df_tf["Close"].astype(float)
        p = float(c.iloc[-1])
        e20 = float(c.ewm(span=20, adjust=False).mean().iloc[-1])
        e50 = float(c.ewm(span=50, adjust=False).mean().iloc[-1])
        rsi = _compute_rsi(c, 14)
        bias = "alcista" if p > e20 > e50 else ("bajista" if p < e20 < e50 else "mixto")
        return {"bias": bias, "rsi": rsi, "ema20": e20, "ema50": e50}
    except Exception:
        return None


def _active_session_utc() -> str:
    try:
        from datetime import datetime, timezone
        h = datetime.now(timezone.utc).hour
        if 12 <= h < 16:
            return "Solapamiento Londres–Nueva York (máxima liquidez institucional)"
        if 7 <= h < 12:
            return "Sesión de Londres (expansión europea)"
        if 16 <= h < 21:
            return "Sesión de Nueva York (tarde)"
        return "Sesión Asiática / Pre-Londres (rango y acumulación)"
    except Exception:
        return "Sesión global"


def _analyze_single_asset(ticker: str, label: str) -> dict[str, Any] | None:
    try:
        is_crypto = ticker.endswith("-USD") or "/USDT" in ticker
        base_sym = ticker.split("/")[0].replace("-USD", "").strip().upper() if is_crypto else None
        live_snap = fetch_binance_live_snapshot(base_sym) if base_sym else None

        df_1d = None
        if is_crypto and base_sym:
            # Priorizar Binance Spot -> Binance Futuros -> Yahoo Finance
            for tk_try in (f"{base_sym}/USDT", f"{base_sym}/USDT:USDT", f"{base_sym}-USD"):
                try:
                    df_try = load_market_data(tk_try, period="6mo", interval="1d")
                    if df_try is not None and not df_try.empty and len(df_try) >= 15:
                        df_1d = df_try
                        ticker = tk_try
                        break
                except Exception:
                    continue
        else:
            df_1d = load_market_data(ticker, period="6mo", interval="1d")

        if df_1d is None or df_1d.empty or len(df_1d) < 12:
            # Si es moneda nueva con menos de 12 velas diarias, usar velas de 1H para análisis técnico real
            if is_crypto and base_sym:
                for tk_try in (f"{base_sym}/USDT:USDT", f"{base_sym}/USDT"):
                    try:
                        df_try = load_market_data(tk_try, period="1mo", interval="1h")
                        if df_try is not None and not df_try.empty and len(df_try) >= 20:
                            df_1d = df_try
                            ticker = tk_try
                            break
                    except Exception:
                        continue
            if df_1d is None or df_1d.empty or len(df_1d) < 12:
                return None

        close = df_1d["Close"].astype(float)
        high = df_1d["High"].astype(float)
        low = df_1d["Low"].astype(float)
        open_s = df_1d["Open"].astype(float) if "Open" in df_1d.columns else close
        vol_s = df_1d["Volume"].astype(float) if "Volume" in df_1d.columns else pd.Series(np.ones(len(close)), index=close.index)

        # Precio real en vivo desde Exchange (priorizando Futuros si el ticker es :USDT, si no Spot)
        price = float(close.iloc[-1])
        if live_snap:
            if ":" in ticker:
                live_p = live_snap.get("futures_price") or live_snap.get("spot_price")
            else:
                live_p = live_snap.get("spot_price") or live_snap.get("futures_price")
            if live_p and live_p > 0:
                price = float(live_p)

        prev_1d = float(close.iloc[-2]) if len(close) >= 2 else price
        prev_5d = float(close.iloc[-6]) if len(close) >= 6 else price
        chg_1d = float(live_snap["chg_24h"]) if (live_snap and live_snap.get("chg_24h") is not None) else (((price / prev_1d) - 1.0) * 100.0 if prev_1d else 0.0)
        chg_5d = ((price / prev_5d) - 1.0) * 100.0 if prev_5d else 0.0

        ema20 = float(close.ewm(span=min(20, len(close)), adjust=False).mean().iloc[-1])
        ema50 = float(close.ewm(span=min(50, len(close)), adjust=False).mean().iloc[-1])
        ema200 = float(close.ewm(span=200, adjust=False).mean().iloc[-1]) if len(close) >= 120 else None
        rsi14 = _compute_rsi(close, 14)
        adx14 = _compute_adx_val(df_1d, 14)
        atr14 = _compute_atr_val(df_1d, 14)
        atr_pct = (atr14 / price) * 100.0 if price else 0.0

        avg_vol_20 = float(vol_s.tail(20).mean()) if len(vol_s) >= 5 else 1.0
        vol_ratio = float(vol_s.iloc[-1]) / max(1e-9, avg_vol_20)

        ema12 = close.ewm(span=12, adjust=False).mean()
        ema26 = close.ewm(span=26, adjust=False).mean()
        macd_line = ema12 - ema26
        macd_sig = macd_line.ewm(span=9, adjust=False).mean()
        macd_hist = float((macd_line - macd_sig).iloc[-1])

        # Bandas de Bollinger (20, 2)
        sma20 = float(close.tail(20).mean())
        std20 = float(close.tail(20).std()) if len(close) >= 20 else atr14
        if not np.isfinite(std20) or std20 <= 0:
            std20 = max(atr14, price * 0.005)
        bb_upper = sma20 + 2.0 * std20
        bb_lower = sma20 - 2.0 * std20
        bb_pos_pct = ((price - bb_lower) / max(1e-9, bb_upper - bb_lower)) * 100.0

        # Swing 20D + Fibonacci + Zona Discount/Premium
        swing_high_20 = float(high.tail(20).max())
        swing_low_20 = float(low.tail(20).min())
        rng_20 = max(1e-9, swing_high_20 - swing_low_20)
        eq_50 = (swing_high_20 + swing_low_20) * 0.5
        fib_382 = swing_high_20 - 0.382 * rng_20
        fib_618 = swing_high_20 - 0.618 * rng_20
        zone_pos = "Discount (<50%)" if price <= eq_50 else "Premium (>50%)"

        # Estructura SMC: BOS / CHoCH + FVG + Order Block
        prev_hi_12 = float(high.iloc[-18:-5].max()) if len(df_1d) >= 18 else swing_high_20
        prev_lo_12 = float(low.iloc[-18:-5].min()) if len(df_1d) >= 18 else swing_low_20
        smc_struct = "Consolidación interna"
        if price > prev_hi_12 and price > ema50:
            smc_struct = "BOS Alcista (ruptura de máximo previo)"
        elif price < prev_lo_12 and price < ema50:
            smc_struct = "BOS Bajista (ruptura de mínimo previo)"
        elif price > prev_hi_12 and price < ema50:
            smc_struct = "Posible CHoCH Alcista (giro temprano)"
        elif price < prev_lo_12 and price > ema50:
            smc_struct = "Posible CHoCH Bajista (giro temprano)"

        fvg_note = "Sin FVG reciente sin mitigar"
        for idx in range(len(df_1d) - 1, max(2, len(df_1d) - 12), -1):
            c_low_now = float(low.iloc[idx])
            c_high_2ago = float(high.iloc[idx - 2])
            c_high_now = float(high.iloc[idx])
            c_low_2ago = float(low.iloc[idx - 2])
            if c_low_now > c_high_2ago:
                fvg_note = f"FVG Alcista en {_format_price(c_high_2ago)}–{_format_price(c_low_now)}"
                break
            if c_high_now < c_low_2ago:
                fvg_note = f"FVG Bajista en {_format_price(c_high_now)}–{_format_price(c_low_2ago)}"
                break

        ob_note = "Sin Order Block claro reciente"
        for idx in range(len(df_1d) - 2, max(1, len(df_1d) - 10), -1):
            body_prev = float(close.iloc[idx] - open_s.iloc[idx])
            body_next = float(close.iloc[idx + 1] - open_s.iloc[idx + 1])
            if body_prev < 0 and body_next > abs(body_prev) * 1.4:
                ob_note = f"Order Block Alcista ({_format_price(float(low.iloc[idx]))}–{_format_price(float(high.iloc[idx]))})"
                break
            if body_prev > 0 and body_next < -abs(body_prev) * 1.4:
                ob_note = f"Order Block Bajista ({_format_price(float(low.iloc[idx]))}–{_format_price(float(high.iloc[idx]))})"
                break

        # Confluencia Multi-Temporal: 15m, 1h, 4h y 1D
        tf_biases: dict[str, str] = {"1D": "alcista" if price > ema20 > ema50 else ("bajista" if price < ema20 < ema50 else "mixto")}
        h1_note = ""
        try:
            df_1h = load_market_data(ticker, period="1mo", interval="1h")
            s1h = _tf_bias_summary(df_1h)
            if s1h:
                tf_biases["1H"] = s1h["bias"]
                h1_note = f"1H: {s1h['bias']} (RSI {s1h['rsi']:.1f})"
            if df_1h is not None and len(df_1h) >= 80:
                df_4h = df_1h.resample("4h").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
                s4h = _tf_bias_summary(df_4h)
                if s4h:
                    tf_biases["4H"] = s4h["bias"]
        except Exception:
            pass
        try:
            df_15m = load_market_data(ticker, period="5d", interval="15m")
            s15m = _tf_bias_summary(df_15m)
            if s15m:
                tf_biases["15M"] = s15m["bias"]
        except Exception:
            pass

        bull_tfs = sum(1 for v in tf_biases.values() if v == "alcista")
        bear_tfs = sum(1 for v in tf_biases.values() if v == "bajista")
        total_tfs = len(tf_biases)
        mtf_summary = ", ".join(f"{k}:{v}" for k, v in tf_biases.items())

        # Barridas de Liquidez (Sweeps), Divergencia RSI, Bollinger Squeeze y Comité 4-Agentes
        last_hi_v = float(high.iloc[-1])
        last_lo_v = float(low.iloc[-1])
        last_op_v = float(open_s.iloc[-1])
        last_rng_v = max(1e-9, last_hi_v - last_lo_v)
        l_wick_v = (min(last_op_v, price) - last_lo_v) / last_rng_v
        u_wick_v = (last_hi_v - max(last_op_v, price)) / last_rng_v
        p10_lo = float(low.iloc[-11:-1].min()) if len(low) >= 12 else swing_low_20
        p10_hi = float(high.iloc[-11:-1].max()) if len(high) >= 12 else swing_high_20
        sweep_note = "Sin barrida reciente"
        if last_lo_v < p10_lo and price > p10_lo and l_wick_v >= 0.30:
            sweep_note = "Barrida de Liquidez Alcista (stops absorbidos en piso)"
        elif last_hi_v > p10_hi and price < p10_hi and u_wick_v >= 0.30:
            sweep_note = "Barrida de Liquidez Bajista (stops absorbidos en techo)"

        std20_m = float(close.tail(20).std()) if len(close) >= 20 else max(1e-9, atr14)
        z_score_m = (price - sma20) / max(1e-9, std20_m)
        bb_squeeze_note = f"Z-Score={z_score_m:+.2f} | " + ("Compresión Bollinger (explosión próxima)" if ((bb_upper - bb_lower) / max(1e-9, sma20)) < 0.04 else "Expansión normal")
        div_note = "Sin divergencia"
        if len(close) >= 14:
            p12_v = float(close.iloc[-12])
            if price < p12_v * 0.992 and rsi14 > 38 and macd_hist > 0:
                div_note = "Divergencia Alcista (agotamiento vendedor)"
            elif price > p12_v * 1.008 and rsi14 < 62 and macd_hist < 0:
                div_note = "Divergencia Bajista (agotamiento comprador)"

        ag_struct = "ALCISTA" if ("Alcista" in smc_struct or "Alcista" in sweep_note) else ("BAJISTA" if ("Bajista" in smc_struct or "Bajista" in sweep_note) else "NEUTRO")
        ag_flow = "ALCISTA" if (bull_tfs >= 2 and macd_hist > 0) else ("BAJISTA" if (bear_tfs >= 2 and macd_hist < 0) else "MIXTO")
        ag_risk = "APROBADO" if (adx14 >= 18.0 and vol_ratio >= 0.75) else "CAUTELA (bajo volumen/rango)"
        ag_crit = "SIN TRAMPA" if not ((bb_pos_pct > 92 and "BOS Alcista" not in smc_struct) or (bb_pos_pct < 8 and "BOS Bajista" not in smc_struct)) else "ALERTA DE TRAMPA EN EXTREMO"
        committee_note = f"Estructura={ag_struct} | Momentum/MTF={ag_flow} | Riesgo={ag_risk} | Crítico={ag_crit}" 

        # Derivados Futuros (Funding Rate, Open Interest, Basis Spot vs Futuros, Apalancamiento seguro)
        fut_note = ""
        if live_snap:
            parts_f = []
            if live_snap.get("spot_price"):
                parts_f.append(f"Spot={_format_price(live_snap['spot_price'])}")
            if live_snap.get("futures_price"):
                parts_f.append(f"Futuros={_format_price(live_snap['futures_price'])}")
            if live_snap.get("funding_rate_pct") is not None:
                fr = live_snap["funding_rate_pct"]
                fr_tag = "sobre-apalancado alcista" if fr > 0.03 else ("presión corta / posible short squeeze" if fr < -0.015 else "neutro")
                parts_f.append(f"Funding={fr:+.4f}% ({fr_tag})")
            if live_snap.get("open_interest"):
                parts_f.append(f"OI={live_snap['open_interest']:,.0f} {base_sym}")
            if parts_f:
                fut_note = " | ".join(parts_f)

        max_lev = "2x–3x" if atr_pct >= 6.0 else ("4x–5x" if atr_pct >= 3.0 else "6x–10x")

        # Régimen y sesgo institucional
        if adx14 < 18.0:
            regime = "Rango / Baja direccionalidad (ADX < 18)"
        elif price > ema20 > ema50:
            regime = "Tendencia Alcista Estructurada"
        elif price < ema20 < ema50:
            regime = "Tendencia Bajista Estructurada"
        else:
            regime = "Transición / Consolidación Mixta"

        # Plan Operativo con TP1 (1:1.25), TP2 (1:1.85), TP3 (1:2.50) e Invalidación
        sl_dist = max(atr14 * 1.4, price * 0.006)
        if adx14 >= 18.0 and price > ema20 > ema50 and rsi14 < 73.0 and (macd_hist > 0 or bull_tfs >= 2):
            action = f"SESGO ALCISTA ({bull_tfs}/{total_tfs} temporalidades a favor; ideal pullback a EMA20/Discount, máx. {max_lev} en Futuros)"
            sl_price = price - sl_dist
            tp1_price = price + sl_dist * 1.25
            tp_price = price + sl_dist * 1.85
            tp3_price = price + sl_dist * 2.50
        elif adx14 >= 18.0 and price < ema20 < ema50 and rsi14 > 27.0 and (macd_hist < 0 or bear_tfs >= 2):
            action = f"SESGO BAJISTA ({bear_tfs}/{total_tfs} temporalidades a favor; ideal rebote a EMA20/Premium, máx. {max_lev} en Futuros)"
            sl_price = price + sl_dist
            tp1_price = price - sl_dist * 1.25
            tp_price = price - sl_dist * 1.85
            tp3_price = price - sl_dist * 2.50
        else:
            action = f"ESPERAR / SIN CONFLUENCIA LIMPIA ({mtf_summary}; esperar ruptura confirmada o retorno a Fib 0.618, máx. {max_lev})"
            sl_price = None
            tp1_price = None
            tp_price = None
            tp3_price = None

        return {
            "ticker": ticker,
            "label": label,
            "price": price,
            "chg_1d": chg_1d,
            "chg_5d": chg_5d,
            "ema20": ema20,
            "ema50": ema50,
            "ema200": ema200,
            "rsi14": rsi14,
            "adx14": adx14,
            "atr14": atr14,
            "atr_pct": atr_pct,
            "vol_ratio": vol_ratio,
            "macd_hist": macd_hist,
            "bb_upper": bb_upper,
            "bb_lower": bb_lower,
            "bb_pos_pct": bb_pos_pct,
            "swing_high_20": swing_high_20,
            "swing_low_20": swing_low_20,
            "eq_50": eq_50,
            "fib_382": fib_382,
            "fib_618": fib_618,
            "zone_pos": zone_pos,
            "smc_struct": smc_struct,
            "sweep_note": sweep_note,
            "bb_squeeze_note": bb_squeeze_note,
            "div_note": div_note,
            "committee_note": committee_note,
            "fvg_note": fvg_note,
            "ob_note": ob_note,
            "mtf_summary": mtf_summary,
            "session": _active_session_utc(),
            "fut_note": fut_note,
            "max_lev": max_lev,
            "exchange_src": (live_snap.get("exchange") if live_snap else "Mercado en vivo"),
            "regime": regime,
            "action": action,
            "sl_price": sl_price,
            "tp1_price": tp1_price,
            "tp_price": tp_price,
            "tp3_price": tp3_price,
            "h1_note": h1_note,
            "last_bar_date": str(df_1d.index[-1])[:16],
        }
    except Exception:
        return None


def _format_price(val: float) -> str:
    if val >= 1000:
        return f"${val:,.2f}"
    if val >= 1:
        return f"${val:,.4f}".rstrip("0").rstrip(".")
    return f"${val:.6f}".rstrip("0").rstrip(".")


def _format_live_market_block(metrics: dict[str, Any]) -> str:
    p_str = _format_price(metrics["price"])
    e20_str = _format_price(metrics["ema20"])
    e50_str = _format_price(metrics["ema50"])
    e200_str = _format_price(metrics["ema200"]) if metrics["ema200"] is not None else "N/D (<200 velas)"
    hi_str = _format_price(metrics["swing_high_20"])
    lo_str = _format_price(metrics["swing_low_20"])

    dir_txt = "subió" if metrics["chg_1d"] >= 0 else "bajó"
    src_tag = metrics.get("exchange_src") or "Mercado en vivo"
    spoken_intro = (
        f"**{metrics['label']}** ({src_tag}) cotiza ahora mismo en **{p_str} dólares**, y {dir_txt} un **{abs(metrics['chg_1d']):.2f}%** en 24h "
        f"({metrics['chg_5d']:+.2f}% en 5 días). Muestra **{metrics['regime'].lower()}**, con soporte clave en **{lo_str} dólares** y resistencia en **{hi_str} dólares**. "
        f"Veredicto actual: **{metrics['action'].lower()}**."
    )
    lines = [
        spoken_intro,
        "",
        f"- **Confluencia Multi-Temporal:** `{metrics['mtf_summary']}` | **Sesión:** {metrics['session']}",
        f"- **Estructura EMA:** EMA20={e20_str} USD | EMA50={e50_str} USD | EMA200={e200_str}",
        f"- **SMC & Liquidez:** {metrics['smc_struct']} | {metrics.get('sweep_note', 'Sin barrida')} | {metrics['ob_note']} | {metrics['fvg_note']}",
        f"- **Comité 4-Agentes & Volatilidad:** {metrics.get('committee_note', '')} | {metrics.get('div_note', '')} | {metrics.get('bb_squeeze_note', '')}",
        f"- **Fibonacci (20D) & Bollinger:** Zona **{metrics['zone_pos']}** (Eq 50%={_format_price(metrics['eq_50'])} USD, Fib 0.382={_format_price(metrics['fib_382'])} USD, Fib 0.618={_format_price(metrics['fib_618'])} USD) | BB Pos={metrics['bb_pos_pct']:.0f}%",
        f"- **Momentum, Volumen y Volatilidad:** RSI(14)={metrics['rsi14']:.1f} | ADX(14)={metrics['adx14']:.1f} | MACD={metrics['macd_hist']:+.4f} | Vol={metrics.get('vol_ratio', 1.0):.2f}x | ATR={_format_price(metrics['atr14'])} USD ({metrics['atr_pct']:.2f}%)",
    ]
    if metrics.get("fut_note"):
        lines.append(f"- **Spot & Futuros en vivo:** {metrics['fut_note']} | Apalancamiento máx. sugerido: **{metrics['max_lev']}**")
    if metrics["sl_price"] is not None and metrics["tp_price"] is not None:
        lines.append(
            f"- **Plan A (1:1.25 / 1:1.85 / 1:2.50):** SL/Invalidación={_format_price(metrics['sl_price'])} USD | TP1={_format_price(metrics['tp1_price'])} USD | TP2={_format_price(metrics['tp_price'])} USD | TP3={_format_price(metrics['tp3_price'])} USD"
        )
        lines.append(
            f"- **Plan B (Si invalida SL):** No promediar en contra; esperar cierre 1H fuera de {_format_price(metrics['sl_price'])} USD y re-evaluar liquidez en {_format_price(metrics['eq_50'])} USD."
        )
    return "\n".join(lines)


def _match_economics_trading_knowledge(query_low: str) -> str:
    """Base de conocimiento técnico-económico verificada para reforzar precisión y rigor."""
    blocks: list[str] = []

    if any(k in query_low for k in ["smc", "smart money", "order block", "fvg", "fair value", "bos", "choch", "liquidez", "estructura"]):
        blocks.append(
            "**Marco Institucional SMC (Smart Money Concepts):**\n"
            "- **BOS (Break of Structure):** Ruptura con cuerpo de vela a favor de la tendencia previa; confirma continuación.\n"
            "- **CHoCH (Change of Character):** Primera ruptura contra la estructura dominante; alerta posible giro tras barrida de liquidez.\n"
            "- **Liquidez (BSL/SSL):** Máximos iguales (Buy-Side Liquidity) y mínimos iguales (Sell-Side Liquidity) concentran stops; las instituciones barren esa liquidez antes de impulsar el movimiento real.\n"
            "- **FVG & Order Block:** El Fair Value Gap es un desequilibrio de 3 velas donde no hubo cruce eficiente; el Order Block es la última vela contraria antes del desplazamiento con volumen/FVG. Priorizar entradas en *Discount* (<50% del impulso) para compras y *Premium* (>50%) para ventas."
        )

    if any(k in query_low for k in ["riesgo", "lote", "lotaje", "kelly", "capital", "drawdown", "stop loss", "take profit", "ratio", "esperanza"]):
        blocks.append(
            "**Gestión Cuantitativa de Riesgo:**\n"
            "- **Tamaño de posición exacto:** `Unidades = (Capital × Riesgo%) / |Precio_Entrada - Stop_Loss|` (regla estándar institucional: **0.5% a 1.5%** de riesgo por operación).\n"
            "- **Esperanza Matemática:** `E = (WinRate × Ganancia_Media) - ((1 - WinRate) × Pérdida_Media)`. Con R:R `1:1.85`, el punto de equilibrio es **35.1% de acierto**.\n"
            "- **Criterio de Kelly fraccional:** `f* = (b·p - q) / b`; usar **Quarter-Kelly (0.25·f*)** para evitar ruina por rachas de varianza."
        )

    if any(k in query_low for k in ["macro", "econom", "fed", "tasa", "interés", "interes", "inflación", "inflacion", "cpi", "ipc", "nfp", "dxy", "bono", "recesión", "recesion", "pib", "banco central"]):
        blocks.append(
            "**Macroeconomía y Correlaciones Intermercado:**\n"
            "- **Tasas reales y DXY:** Cuando la FED sube tasas o mantiene tono *hawkish*, suben los rendimientos reales (`US10Y`) y el dólar (`DXY`), presionando a la baja a activos de riesgo (Nasdaq, BTC) y al Oro sin rendimiento.\n"
            "- **Liquidez Global (QE vs. QT):** La expansión de balances de bancos centrales (QE) y recortes de tasas suelen expandir múltiplos tecnológicos y criptoactivos; el ajuste cuantitativo (QT) contrae liquidez y eleva la volatilidad (`VIX`).\n"
            "- **Catalizadores clave:** IPC/CPI, PCE (métrica favorita de la FED), NFP y decisiones FOMC generan picos de spread y barridas de liquidez; evitar entradas apalancadas minutos antes del dato."
        )

    if any(k in query_low for k in ["otc", "binarias", "iq option", "quotex", "pocket option", "olymp"]):
        blocks.append(
            "**Disciplina en Mercados OTC:**\n"
            "- Los pares OTC no cotizan en un libro centralizado interbancario; los precios son sintéticos del bróker fuera de sesión.\n"
            "- **Regla operativa:** Exigir rechazo claro de mecha en niveles redondos o zonas de oferta/demanda con vela de confirmación, operar solo en expiraciones limpias, **prohibido usar martingala** tras pérdidas y detener la sesión ante 2–3 pérdidas consecutivas."
        )

    if any(k in query_low for k in ["futuros", "funding", "open interest", "orderflow", "delta", "liquidacion", "liquidación", "cme"]):
        blocks.append(
            "**Microestructura de Futuros y Perpetuos:**\n"
            "- **Open Interest (OI) + Precio:** Precio sube + OI sube = entrada real de largos; Precio sube + OI baja = *short squeeze* (cierre de cortos, menor sostenibilidad).\n"
            "- **Funding Rate extremo:** Tasas muy positivas indican sobre-apalancamiento alcista susceptible a barrida bajista para limpiar liquidaciones."
        )

    return "\n\n".join(blocks)




def _match_universal_knowledge(query_low: str) -> str:
    """Base de conocimiento multidisciplinaria fluida, profunda y con analogías claras."""
    blocks: list[str] = []

    # Física Cuántica (Qubits, Transmon, Pares de Cooper, Decoherencia, Entrelazamiento)
    if any(k in query_low for k in [
        "qubit", "transmon", "cooper", "superconductor", "decoherencia", "superposición", "superposicion",
        "entrelazamiento", "cuántica", "cuantica", "schrödinger", "schrodinger", "efecto túnel", "efecto tunel",
        "heisenberg", "incertidumbre", "computación cuántica", "computacion cuantica", "spin", "espín", "espin"
    ]):
        blocks.append(
            "En el mundo cuántico las reglas cambian por completo frente a lo que vemos a diario. "
            "Un **qubit** no es un bit clásico atrapado en 0 o 1: gracias a la **superposición**, puede estar en una combinación de ambos estados al mismo tiempo, como una moneda girando en el aire antes de caer. "
            "En los procesadores superconductores tipo **transmon**, se enfrían circuitos cerca del cero absoluto para que los electrones se unan en **pares de Cooper** y fluyan sin resistencia como una sola onda cuántica coherente. "
            "Su mayor reto es la **decoherencia**: cualquier vibración o calor mínimo del entorno rompe ese equilibrio en apenas microsegundos, por eso aislar y corregir errores cuánticos es la gran carrera de la física actual."
        )

    # Cosmología, Astrofísica y Espacio (Polvo de estrellas, Agujeros negros, Materia oscura, Tiempo luz, Galaxias)
    if any(k in query_low for k in [
        "polvo de estrellas", "agujero negro", "agujeros negros", "materia oscura", "energía oscura", "energia oscura",
        "tiempo luz", "año luz", "años luz", "big bang", "universo", "galaxia", "supernova", "estrella",
        "estrellas", "sol ", "el sol", "planeta", "sistema solar", "luna", "marte", "júpiter", "jupiter", "cosmos", "fermi"
    ]):
        blocks.append(
            "El cosmos funciona como una fábrica gigante de elementos y escalas extremas. "
            "Literalmente somos **polvo de estrellas**: el carbono de tus células, el hierro de tu sangre y el oxígeno que respiras se forjaron en el núcleo de estrellas antiguas que explotaron como supernovas hace miles de millones de años. "
            "Para medir distancias tan inmensas usamos el **año luz** (la distancia que recorre la luz en un año, unos 9.46 billones de kilómetros; por eso mirar galaxias lejanas es mirar al pasado). "
            "Además, toda la materia visible —estrellas, planetas y nosotros— apenas representa cerca del 5% del universo; el resto es **materia oscura** (que mantiene unidas a las galaxias con su gravedad invisible) y **energía oscura** (que acelera la expansión del espacio)."
        )

    # Filosofía, Conciencia, Propósito y Pensamiento Crítico
    if any(k in query_low for k in [
        "propósito", "proposito", "existimos", "sentido de la vida", "conciencia", "libre albedrío", "libre albedrio",
        "filosofía", "filosofia", "sócrates", "socrates", "platón", "platon", "aristóteles", "aristoteles",
        "estoicismo", "estoico", "kant", "nietzsche", "paradoja", "existencia", "ética", "etica", "democracia"
    ]):
        blocks.append(
            "En filosofía, la gran pregunta no es solo *por qué* funciona el universo, sino *para qué* construimos sentido dentro de él. "
            "Desde la Grecia clásica —con Sócrates enseñando a cuestionar certezas mediante preguntas, Platón explorando el mundo de las ideas y Aristóteles sistematizando la lógica— hasta el **estoicismo** (distinguir lo que controlas de lo que no), el pensamiento humano busca brújula en medio de la incertidumbre. "
            "Sobre la conciencia y el propósito: a diferencia de una piedra o una estrella, los seres humanos no venimos con un manual impreso; creamos propósito al elegir qué valorar, qué aprender y qué huella dejar."
        )

    # Mecánica automotriz e industrial
    if any(k in query_low for k in ["motor", "4 tiempos", "cuatro tiempos", "pistón", "piston", "bujía", "bujia", "cilindro", "combustión", "combustion", "cigüeñal", "ciguenal"]):
        blocks.append(
            "Un motor de cuatro tiempos convierte energía química en movimiento en cuatro latidos precisos: "
            "primero aspira mezcla de aire y combustible (admisión); luego el pistón la comprime con fuerza; después la chispa o compresión detona la mezcla empujando el pistón hacia abajo (expansión, el único tiempo que genera trabajo); "
            "y por último expulsa los gases quemados por el escape. Cada ciclo completo toma dos vueltas exactas del cigüeñal."
        )
    if any(k in query_low for k in ["torque", "par motor", "caballos de fuerza", "potencia mecánica", "potencia mecanica", "rpm", "transmisión", "transmision", "embrague", "caja de cambios"]):
        blocks.append(
            "En mecánica, el **torque** es la fuerza pura de giro que empuja desde cero (como cuando aflojas una tuerca apretada con una palanca larga), mientras que la **potencia** mide qué tan rápido puedes entregar ese torque a altas revoluciones (`Potencia = Torque × velocidad angular`). "
            "La caja de cambios actúa como multiplicador inteligente: en marchas bajas sacrifica velocidad para darte máximo empuje, y en marchas altas relaja el motor para sostener velocidad."
        )
    if any(k in query_low for k in ["alternador", "batería", "bateria", "freno", "frenos", "abs", "radiador", "refrigeración", "refrigeracion", "suspensión", "suspension", "inyector", "mecánica", "mecanica"]):
        if not blocks:
            blocks.append(
                "En mecánica aplicada, cada sistema equilibra energía y fricción: el alternador convierte giro del motor en electricidad para recargar la batería; "
                "los frenos hidráulicos multiplican la fuerza de tu pie mediante el principio de Pascal en un fluido incompresible (y el ABS libera micro-pulsos para evitar que la rueda pierda tracción); "
                "y la refrigeración mantiene el bloque cerca de 90 °C para evitar dilataciones destructivas."
            )

    # Física clásica, Termodinámica y Electricidad
    if any(k in query_low for k in ["newton", "inercia", "fuerza", "aceleración", "aceleracion", "gravedad", "caída libre", "caida libre", "cinemática", "cinematica"]):
        blocks.append(
            "Las tres leyes de Newton son el código fuente del movimiento cotidiano: por **inercia**, todo objeto sigue quieto o en línea recta hasta que algo lo empuja; "
            "su aceleración depende de cuánta fuerza aplicas dividida entre su masa (`F = m × a`); y cada empuje recibe una respuesta igual en sentido contrario. "
            "En caída libre cerca de la Tierra, la gravedad acelera cualquier objeto unos 9.81 m/s² independientemente de su peso (si quitamos el aire)."
        )
    if any(k in query_low for k in ["termodinámica", "termodinamica", "entropía", "entropia", "calor", "energía", "energia", "conservación", "conservacion", "trabajo mecánico", "trabajo mecanico"]):
        blocks.append(
            "La termodinámica gobierna el flujo de energía en el universo: la primera ley dice que la energía nunca desaparece, solo cambia de traje (de química a cinética o térmica). "
            "La segunda ley introduce la **entropía**, que es la tendencia natural de los sistemas a dispersar energía y desordenarse; por eso una taza de café caliente siempre se enfría y ninguna máquina alcanza el 100% de eficiencia."
        )
    if any(k in query_low for k in ["ohm", "voltaje", "corriente", "amperio", "resistencia eléctrica", "resistencia electrica", "electricidad", "circuito", "magnetismo", "electromagnetismo", "watt", "vatio"]):
        blocks.append(
            "Piensa en un circuito eléctrico como agua en una tubería: el **voltaje** (voltios) es la presión que empuja, la **corriente** (amperios) es el caudal de electrones que circula y la **resistencia** (ohmios) es qué tan estrecha está la tubería (`V = I × R`). "
            "La potencia eléctrica (`P = V × I`, en vatios) mide cuánta energía está haciendo trabajo real por segundo."
        )
    if any(k in query_low for k in ["relatividad", "einstein", "velocidad de la luz", "fotón", "foton", "física", "fisica"]):
        if not blocks:
            blocks.append(
                "La relatividad de Einstein demostró que espacio y tiempo no son un escenario rígido, sino un tejido flexible que se curva con la gravedad y cambia de ritmo según qué tan rápido te muevas. "
                "Y su famosa ecuación `E = m·c²` revela que la masa es básicamente energía ultra-concentrada: un gramo de materia encierra tanta energía como miles de toneladas de combustible."
            )

    # Educación, Aprendizaje y Psicología / Neurociencia
    if any(k in query_low for k in ["estudiar", "aprendizaje", "pedagogía", "pedagogia", "enseñar", "ensenar", "educación", "educacion", "didáctica", "didactica", "feynman", "pomodoro", "memorizar", "constructivismo", "bloom"]):
        blocks.append(
            "Para aprender cualquier tema complejo rápido, la ciencia cognitiva apunta a tres pilares: **recuperación activa** (cerrar los apuntes y forzarte a recordar), "
            "**repetición espaciada** (repasar justo antes de olvidar: día 1, 3, 7 y 21) y la **técnica Feynman**: explicar la idea en palabras tan simples que cualquiera la entienda; donde te trabas, ahí está justo lo que te falta dominar."
        )
    if any(k in query_low for k in ["corazón", "corazon", "cerebro", "neurona", "sangre", "pulmón", "pulmon", "psicología", "psicologia", "memoria humana", "dopamina", "ansiedad", "sistema nervioso", "sueño", "sueno", "neuroplasticidad"]):
        blocks.append(
            "Tu cerebro es una red viva de unos 86 mil millones de neuronas que se reconfiguran constantemente (**neuroplasticidad**) según lo que practicas y piensas. "
            "La **dopamina** no es solo placer: es el neurotransmisor de la anticipación y la motivación que impulsa a buscar metas; y durante el sueño profundo el cerebro limpia desechos metabólicos y consolida los recuerdos del día pasando datos del hipocampo a la corteza."
        )

    # Biología, Genética y Química
    if any(k in query_low for k in ["fotosíntesis", "fotosintesis", "célula", "celula", "adn", "crispr", "genética", "genetica", "evolución", "evolucion", "mitocondria", "biología", "biologia"]):
        blocks.append(
            "En biología, el **ADN** funciona como el código fuente de cada ser vivo escrito con cuatro letras químicas (A, T, C, G), y herramientas modernas como **CRISPR** permiten editar secuencias específicas con precisión quirúrgica. "
            "Dentro de cada célula, las mitocondrias actúan como centrales eléctricas produciendo ATP, mientras que en las plantas la fotosíntesis captura luz solar y CO₂ para fabricar energía química y liberar el oxígeno que sostiene la vida."
        )
    if any(k in query_low for k in ["átomo", "atomo", "tabla periódica", "tabla periodica", "enlace químico", "enlace quimico", "molécula", "molecula", "química", "quimica"]):
        blocks.append(
            "Toda la materia que tocas está hecha de átomos: un núcleo diminuto y densísimo de protones y neutrones rodeado por una nube de electrones. "
            "Lo fascinante es que casi todo el volumen de un átomo es espacio vacío; las cosas se sienten sólidas por las fuerzas electromagnéticas entre sus electrones, que al compartirse o transferirse forman enlaces químicos y moléculas como el agua (H₂O)."
        )

    # Inteligencia Artificial, Programación, Criptografía y Redes
    if any(k in query_low for k in ["inteligencia artificial", "red neuronal", "redes neuronales", "machine learning", "transformer", "llm", "chatgpt", "gemini", "agi", "ia "]):
        blocks.append(
            "La inteligencia artificial moderna funciona mediante arquitecturas **Transformer** y redes neuronales entrenadas con billones de palabras, código e imágenes. "
            "Su secreto es el mecanismo de **atención**: en lugar de leer palabra por palabra de forma aislada, conecta el significado de cada término con toda la frase y el contexto previo, prediciendo ideas coherentes y razonando paso a paso cuando se combina con herramientas de búsqueda y cálculo en vivo."
        )
    if any(k in query_low for k in ["programación", "programacion", "python", "algoritmo", "base de datos", "sql", "api", "variable", "función", "funcion", "bucle"]):
        blocks.append(
            "Programar es traducir lógica humana en instrucciones precisas que una máquina ejecuta sin ambigüedad. "
            "Un algoritmo combina memoria (variables y bases de datos), decisiones (condicionales), repetición controlada (bucles) y comunicación entre sistemas mediante APIs para automatizar desde un cálculo simple hasta plataformas enteras en la nube."
        )
    if any(k in query_low for k in ["ciberseguridad", "encriptación", "encriptacion", "cifrado", "blockchain", "hash", "sha", "red ", "tcp", "ip ", "servidor", "nube", "cloud", "linux", "docker"]):
        blocks.append(
            "En redes y seguridad digital, los datos viajan divididos en paquetes por protocolos TCP/IP y protegidos con cifrado TLS/HTTPS para que nadie en el camino pueda leerlos. "
            "Las funciones **hash** (como SHA-256) convierten cualquier archivo en una huella digital única e irreversible, base tanto de la seguridad de contraseñas como de las cadenas de bloques (blockchain)."
        )

    # Matemáticas, Probabilidad y Teoría de Juegos
    if any(k in query_low for k in ["derivada", "integral", "pitágoras", "pitagoras", "cuadrática", "cuadratica", "regla de tres", "porcentaje", "probabilidad", "bayes", "nash", "teoría de juegos", "teoria de juegos", "matemática", "matematica"]):
        blocks.append(
            "Las matemáticas son el lenguaje de los patrones: la **derivada** mide la velocidad exacta del cambio en un instante (la pendiente de la curva), y la **integral** suma todos esos instantes para calcular el total acumulado. "
            "En incertidumbre, el **teorema de Bayes** enseña a actualizar tus probabilidades cada vez que aparece nueva evidencia real, y la **teoría de juegos** analiza decisiones estratégicas donde tu mejor jugada depende de lo que hagan los demás."
        )

    # Fluidos, Presión y Óptica
    if any(k in query_low for k in ["presión", "presion", "arquímedes", "arquimedes", "pascal", "bernoulli", "fluido", "óptica", "optica", "refracción", "refraccion", "sonido", "onda"]):
        blocks.append(
            "En fluidos y ondas: la presión reparte una fuerza sobre un área (`P = F / A`). Pascal explica cómo la hidráulica multiplica fuerzas; Arquímedes explica por qué flotan los barcos (empuje igual al peso del agua desplazada); "
            "y Bernoulli demuestra que cuando un fluido acelera su presión baja, el principio que mantiene a un avión en el aire. Las ondas, como el sonido o la luz, transportan energía e información sin mover materia de forma permanente."
        )

    # Historia y Geopolítica
    if any(k in query_low for k in ["revolución industrial", "revolucion industrial", "segunda guerra", "primera guerra", "renacimiento", "historia", "geopolítica", "geopolitica", "imperio", "civilización", "civilizacion"]):
        blocks.append(
            "La historia avanza en saltos tecnológicos y energéticos: desde la agricultura que permitió las primeras ciudades, pasando por la imprenta y el Renacimiento que dispararon la ciencia, hasta la Revolución Industrial del siglo XVIII, "
            "donde la máquina de vapor y luego la electricidad multiplicaron la productividad humana más en dos siglos que en los diez mil años anteriores."
        )

    return "\n\n".join(blocks)



_NEWS_INTENT_RE = re.compile(
    r"\b(noticias?|actualidad|hoy|ayer|última\s+hora|ultima\s+hora|reciente|qué\s+pasó|que\s+paso|tendencia\s+hoy|evento\s+de\s+hoy)\b",
    re.I,
)


def _reconstruct_openalex_abstract(inv: dict[str, list[int]] | None) -> str:
    if not isinstance(inv, dict) or not inv:
        return ""
    pos_words: list[tuple[int, str]] = []
    for word, positions in inv.items():
        for pos in positions:
            pos_words.append((pos, word))
    pos_words.sort(key=lambda x: x[0])
    return " ".join(w for _, w in pos_words)[:1400]


_FICTION_BOOK_RE = re.compile(
    r"\b(fiction|ficci[óo]n|novel|novela|cuento|cuentos|story|stories|romance|fantasy|fantas[íi]a|poetry|poes[íi]a|juvenile|comics|manga)\b",
    re.I,
)


def _search_openlibrary_books(query: str, max_results: int = 5) -> list[dict[str, str]]:
    """Busca libros técnicos, enciclopédicos y educativos en Open Library (excluye novelas y cuentos)."""
    q = urllib.parse.quote_plus(query)
    url = f"https://openlibrary.org/search.json?q={q}&limit={max_results + 4}"
    items: list[dict[str, str]] = []
    try:
        data = json.loads(_http_get(url, timeout=6))
        for doc in data.get("docs") or []:
            title = (doc.get("title") or "").strip()
            subjects_list = doc.get("subject") or []
            subjects = ", ".join(subjects_list[:6])
            if _FICTION_BOOK_RE.search(subjects) or _FICTION_BOOK_RE.search(title):
                continue
            authors = ", ".join((doc.get("author_name") or [])[:2])
            first_sent = doc.get("first_sentence")
            if isinstance(first_sent, list):
                first_sent = " ".join(str(x) for x in first_sent)
            key = (doc.get("key") or "").strip()
            link = f"https://openlibrary.org{key}" if key else "https://openlibrary.org"
            parts = []
            if first_sent:
                parts.append(str(first_sent).strip())
            if subjects:
                parts.append(f"Temas del libro: {subjects}.")
            if authors:
                parts.append(f"Autor: {authors}.")
            content = " ".join(parts).strip()
            if title and len(content) > 25:
                items.append({"title": f"{title} (Libro Técnico / Enciclopedia)", "url": link, "content": content[:1400]})
            if len(items) >= max_results:
                break
    except Exception:
        pass
    return items


def _search_openalex_books(query: str, max_results: int = 4) -> list[dict[str, str]]:
    """Busca en OpenAlex (textos académicos, libros de ingeniería, física, mecánica y educación)."""
    q = urllib.parse.quote_plus(query)
    url = f"https://api.openalex.org/works?search={q}&per-page={max_results}"
    items: list[dict[str, str]] = []
    try:
        data = json.loads(_http_get(url, timeout=6))
        for w in data.get("results") or []:
            title = (w.get("title") or "").strip()
            abstract = _reconstruct_openalex_abstract(w.get("abstract_inverted_index"))
            link = (w.get("doi") or w.get("id") or "https://openalex.org").strip()
            if title and len(abstract) > 60:
                items.append({"title": f"{title} (Texto Académico)", "url": link, "content": abstract})
    except Exception:
        pass
    return items


def search_world_books(query: str, max_per_source: int = 4) -> list[dict[str, str]]:
    """Consulta libros de texto, manuales, enciclopedias y publicaciones académicas (Google Books + Open Library + OpenAlex, sin cuentos)."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        f_gb_es = pool.submit(_search_google_books, query, max_per_source, "es")
        f_gb_all = pool.submit(_search_google_books, query, 3, "")
        f_ol = pool.submit(_search_openlibrary_books, query, max_per_source)
        f_oa = pool.submit(_search_openalex_books, query, 4)
        res = f_gb_es.result() + f_gb_all.result() + f_ol.result() + f_oa.result()
    seen: set[str] = set()
    unique: list[dict[str, str]] = []
    for item in res:
        k = item.get("title", "").lower()[:60]
        if k and k not in seen:
            seen.add(k)
            unique.append(item)
    return unique



def search_duckduckgo_instant(query: str) -> dict[str, str]:
    q = urllib.parse.quote_plus(query)
    url = f"https://api.duckduckgo.com/?q={q}&format=json&no_html=1&skip_disambig=1"
    try:
        data = json.loads(_http_get(url, timeout=6))
        abstract = (data.get("AbstractText") or "").strip()
        heading = (data.get("Heading") or "").strip()
        abs_url = (data.get("AbstractURL") or "").strip()
        if abstract and "wikipedia" not in abs_url.lower():
            return {"heading": heading, "text": abstract, "url": abs_url}
        for topic in data.get("RelatedTopics", [])[:3]:
            if isinstance(topic, dict) and topic.get("Text"):
                return {
                    "heading": heading or query,
                    "text": str(topic.get("Text", "")).strip(),
                    "url": str(topic.get("FirstURL", "")).strip(),
                }
    except Exception:
        pass
    return {}


def _search_google_web(query: str, max_results: int = 5) -> list[tuple[str, str, str]]:
    """Consulta directa a Google Search (modo HTML básico gbv=1) para extraer enlaces y snippets."""
    q = urllib.parse.quote_plus(query)
    url = f"https://www.google.com/search?q={q}&hl=es&gbv=1"
    items: list[tuple[str, str, str]] = []
    try:
        raw = _http_get(url, timeout=7)
        for m in re.finditer(r'<a[^>]+href="/url\?q=(https?://[^"&]+)[^"]*"[^>]*>(.*?)</a>', raw, flags=re.S | re.I):
            href = urllib.parse.unquote(m.group(1))
            if any(bad in href for bad in ("google.com", "gstatic.com", "youtube.com/signin", "accounts.google", "wikipedia.org", "wiktionary.org")):
                continue
            title = re.sub(r"<[^>]+>", "", html.unescape(m.group(2))).strip()
            if not title or len(title) < 4:
                continue
            # Buscar snippet cercano después del enlace
            tail = raw[m.end():m.end() + 900]
            tail_txt = re.sub(r"<[^>]+>", " ", html.unescape(tail))
            tail_txt = re.sub(r"\s+", " ", tail_txt).strip()
            snip = tail_txt[:280] if len(tail_txt) > 40 else ""
            items.append((title[:100], href, snip))
            if len(items) >= max_results:
                break
    except Exception:
        pass
    return items


def _search_google_books(query: str, max_results: int = 4, lang_restrict: str = "es") -> list[dict[str, str]]:
    """Consulta oficial a Google Books API (millones de libros del mundo, sin API key)."""
    q = urllib.parse.quote_plus(query)
    lang_param = f"&langRestrict={lang_restrict}" if lang_restrict else ""
    url = f"https://www.googleapis.com/books/v1/volumes?q={q}{lang_param}&maxResults={max_results}"
    items: list[dict[str, str]] = []
    try:
        data = json.loads(_http_get(url, timeout=6))
        for vol in data.get("items") or []:
            info = vol.get("volumeInfo") or {}
            s_info = vol.get("searchInfo") or {}
            title = (info.get("title") or "").strip()
            cats = " ".join(info.get("categories") or [])
            if _FICTION_BOOK_RE.search(cats):
                continue
            authors = ", ".join((info.get("authors") or [])[:2])
            desc = (info.get("description") or s_info.get("textSnippet") or "").strip()
            desc = re.sub(r"<[^>]+>", "", html.unescape(desc)).strip()
            link = (info.get("infoLink") or info.get("previewLink") or "https://books.google.com").strip()
            if title and desc and len(desc) > 35:
                full_c = f"{desc} (Autor: {authors})." if authors else desc
                items.append({"title": f"{title} (Google Books)", "url": link, "content": full_c[:1600]})
    except Exception:
        pass
    return items

def _search_bing_web(query: str, max_results: int = 4) -> list[tuple[str, str, str]]:
    q = urllib.parse.quote_plus(query)
    url = f"https://www.bing.com/search?q={q}&setlang=es"
    items: list[tuple[str, str, str]] = []
    try:
        raw = _http_get(url, timeout=7)
        blocks = re.findall(r'<li[^>]+class="b_algo"[^>]*>(.*?)</li>', raw, flags=re.S | re.I)
        for blk in blocks[: max_results + 2]:
            m_link = re.search(r'<h2[^>]*>.*?<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', blk, flags=re.S | re.I)
            if not m_link:
                continue
            href = html.unescape(m_link.group(1)).strip()
            title = re.sub(r"<[^>]+>", "", html.unescape(m_link.group(2))).strip()
            m_snip = re.search(r'<p[^>]*>(.*?)</p>', blk, flags=re.S | re.I)
            snip = re.sub(r"<[^>]+>", "", html.unescape(m_snip.group(1))).strip() if m_snip else ""
            if href.startswith("http") and "bing.com" not in href and "wikipedia.org" not in href:
                items.append((title or href, href, snip))
            if len(items) >= max_results:
                break
    except Exception:
        pass
    return items


def _search_ddg_web(query: str, max_results: int = 4) -> list[tuple[str, str, str]]:
    q = urllib.parse.quote_plus(query)
    items: list[tuple[str, str, str]] = []
    for search_url in (f"https://html.duckduckgo.com/html/?q={q}", f"https://lite.duckduckgo.com/lite/?q={q}"):
        try:
            raw = _http_get(search_url, timeout=7)
            matches = re.findall(
                r'<a[^>]+class="(?:result__a|result-link)"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
                raw,
                flags=re.S | re.I,
            )
            snippets = re.findall(
                r'class="(?:result__snippet|result-snippet)"[^>]*>(.*?)</(?:a|td|div|span)>',
                raw,
                flags=re.S | re.I,
            )
            for idx, (href, title_html) in enumerate(matches[: max_results + 2]):
                title = re.sub(r"<[^>]+>", "", html.unescape(title_html)).strip()
                real_url = href
                if "uddg=" in href:
                    parsed = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                    if "uddg" in parsed and parsed["uddg"]:
                        real_url = parsed["uddg"][0]
                snip = re.sub(r"<[^>]+>", "", html.unescape(snippets[idx])).strip() if idx < len(snippets) else ""
                if real_url.startswith("http") and "duckduckgo.com" not in real_url and "wikipedia.org" not in real_url:
                    items.append((title or real_url, real_url, snip))
                if len(items) >= max_results:
                    break
            if items:
                break
        except Exception:
            continue
    return items


def _search_google_news_rss(query: str, max_results: int = 3) -> list[dict[str, str]]:
    q = urllib.parse.quote_plus(query)
    url = f"https://news.google.com/rss/search?q={q}&hl=es-419&gl=VE&ceid=VE:es-419"
    items: list[dict[str, str]] = []
    try:
        raw = _http_get(url, timeout=6)
        for blk in re.findall(r"<item>(.*?)</item>", raw, flags=re.S | re.I)[:max_results]:
            t_m = re.search(r"<title>(.*?)</title>", blk, flags=re.S | re.I)
            l_m = re.search(r"<link>(.*?)</link>", blk, flags=re.S | re.I)
            d_m = re.search(r"<pubDate>(.*?)</pubDate>", blk, flags=re.S | re.I)
            title = html.unescape(re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", t_m.group(1))).strip() if t_m else ""
            link = html.unescape(l_m.group(1)).strip() if l_m else ""
            pub = html.unescape(d_m.group(1)).strip()[:16] if d_m else ""
            if title and link:
                items.append({"title": title, "url": link, "content": f"{title} ({pub})."})
    except Exception:
        pass
    return items


def search_web_sources(query: str, max_pages: int = 6, include_news: bool = False) -> list[dict[str, str]]:
    """Motor multi-fuente conectado a Google (Google Web + Google Books) + Bing + DuckDuckGo (sin noticias salvo que se pidan)."""
    with ThreadPoolExecutor(max_workers=5) as pool:
        f_gweb = pool.submit(_search_google_web, query, 5)
        f_gbooks = pool.submit(_search_google_books, query, 3)
        f_bing = pool.submit(_search_bing_web, query, 4)
        f_ddg = pool.submit(_search_ddg_web, query, 4)
        f_news = pool.submit(_search_google_news_rss, query, 3) if include_news else None
        gweb_hits = f_gweb.result()
        gbooks_hits = f_gbooks.result()
        bing_hits = f_bing.result()
        ddg_hits = f_ddg.result()
        news_hits = f_news.result() if f_news else []

    candidates: list[tuple[str, str, str]] = []
    seen_urls: set[str] = set()
    for title, url, snip in gweb_hits + bing_hits + ddg_hits:
        norm = url.split("#")[0].rstrip("/")
        if norm not in seen_urls:
            seen_urls.add(norm)
            candidates.append((title, url, snip))
        if len(candidates) >= max_pages:
            break

    def _fetch_page(item: tuple[str, str, str]) -> dict[str, str] | None:
        title, url, snip = item
        try:
            body = _http_get(url, timeout=6)
            text = _strip_html_to_text(body, max_chars=2400)
            if len(text) > 160:
                return {"title": title, "url": url, "content": text}
        except Exception:
            pass
        if len(snip) > 45:
            return {"title": title, "url": url, "content": snip}
        return None

    pages: list[dict[str, str]] = []
    if candidates:
        with ThreadPoolExecutor(max_workers=min(5, len(candidates))) as pool:
            for res in pool.map(_fetch_page, candidates):
                if res:
                    pages.append(res)

    for gb in gbooks_hits:
        pages.append(gb)
    for nh in news_hits:
        if len(pages) >= max_pages + 4:
            break
        pages.append(nh)
    return pages



_RAG_INDEX_PATH = Path(__file__).resolve().parent.parent / "data" / "atlas_rag_index.json"

_SPANISH_STOPWORDS = {
    "que", "qué", "como", "cómo", "cual", "cuál", "donde", "dónde", "quien", "quién",
    "para", "por", "con", "sin", "sobre", "entre", "desde", "hasta", "hacia", "una",
    "uno", "unos", "unas", "los", "las", "del", "al", "es", "son", "fue", "era",
    "esta", "está", "este", "esto", "esa", "eso", "mas", "más", "muy", "pero",
    "porque", "cuando", "cuándo", "todo", "toda", "todos", "todas", "tiene", "tienen",
    "hacer", "hace", "puede", "pueden", "dime", "explicame", "explícame", "atlas",
}

_TRUSTED_DOMAINS = (
    "books.google.com", "openlibrary.org", "gutenberg.org", "openalex.org",
    ".edu", ".gov", ".gob", "nasa.gov", "who.int", "rae.es",
    "khanacademy.org", "britannica.com", "mit.edu", "stanford.edu", "harvard.edu",
    "arxiv.org", "nature.com", "sciencedirect.com", "scielo.org", "redalyc.org",
    "investopedia.com", "reuters.com", "bloomberg.com", "binance.com", "python.org",
    "developer.mozilla.org", "microsoft.com", "google.com", "unam.mx", "csic.es",
)


def _tokenize_rag(text: str) -> list[str]:
    words = re.findall(r"[a-záéíóúüñ0-9]{3,}", text.lower())
    return [w for w in words if w not in _SPANISH_STOPWORDS]


def _score_domain_authority(url: str) -> float:
    u = (url or "").lower()
    score = 1.0
    for dom in _TRUSTED_DOMAINS:
        if dom in u:
            score += 0.65
            break
    if any(b in u for b in ("books.google.com", "openlibrary.org", "gutenberg.org", "openalex.org")):
        score += 0.45
    return score


def _build_pro_subqueries(effective_q: str, search_term: str) -> list[str]:
    """Búsqueda Pro estilo Perplexity: genera múltiples sub-consultas complementarias."""
    queries: list[str] = []
    q_clean = re.sub(r"\s+", " ", effective_q).strip()
    st_clean = re.sub(r"\s+", " ", search_term).strip()
    if q_clean:
        queries.append(q_clean)
    if st_clean and st_clean.lower() != q_clean.lower():
        queries.append(st_clean)
    tokens = _tokenize_rag(st_clean or q_clean)
    if len(tokens) >= 2:
        focus_q = " ".join(tokens[:5])
        if focus_q.lower() not in {x.lower() for x in queries}:
            queries.append(focus_q)
    return queries[:3]


def _chunk_text_rag(text: str, max_chunk: int = 520) -> list[str]:
    raw_parts = [re.sub(r"\s+", " ", x).strip() for x in re.split(r"\n+|(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ])", text) if x.strip()]
    chunks: list[str] = []
    buf = ""
    for part in raw_parts:
        if len(part) < 35 or _NOISE_PATTERNS.search(part):
            continue
        if len(buf) + len(part) + 1 <= max_chunk:
            buf = f"{buf} {part}".strip() if buf else part
        else:
            if len(buf) >= 70:
                chunks.append(buf)
            buf = part[:max_chunk]
    if len(buf) >= 70:
        chunks.append(buf)
    return chunks


def _load_rag_index() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if is_supabase_configured():
        try:
            sb_rows = sb_select("atlas_rag_chunks", {"order": "id.desc", "limit": "500"})
            if sb_rows:
                items.extend(
                    {
                        "title": str(r.get("title", "Fuente")),
                        "url": str(r.get("url", "")),
                        "text": str(r.get("text", "")),
                        "auth": float(r.get("auth", 1.0)),
                    }
                    for r in sb_rows
                    if r.get("text")
                )
        except Exception:
            pass
    try:
        if _RAG_INDEX_PATH.exists():
            data = json.loads(_RAG_INDEX_PATH.read_text(encoding="utf-8"))
            if isinstance(data, list):
                seen = {str(x.get("text", ""))[:80].lower() for x in items}
                for d in data:
                    if str(d.get("text", ""))[:80].lower() not in seen:
                        items.append(d)
    except Exception:
        pass
    return items


def _save_rag_index(items: list[dict[str, Any]], new_items: list[dict[str, Any]] | None = None) -> None:
    if is_supabase_configured() and new_items:
        try:
            batch = [
                {
                    "title": str(it.get("title", "Fuente"))[:140],
                    "url": str(it.get("url", ""))[:300],
                    "text": str(it.get("text", ""))[:1000],
                    "auth": float(it.get("auth", 1.0)),
                }
                for it in new_items[:12]
                if it.get("text")
            ]
            if batch:
                sb_insert("atlas_rag_chunks", batch)
        except Exception:
            pass
    try:
        _RAG_INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
        _RAG_INDEX_PATH.write_text(json.dumps(items[-2000:], ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _rag_index_and_retrieve(
    query: str,
    wiki_hits: list[dict[str, str]],
    web_hits: list[dict[str, str]],
    top_k: int = 6,
) -> list[dict[str, Any]]:
    """Indexa párrafos de alta calidad en el índice propio de ATLAS y recupera los top-k chunks por relevancia (RAG)."""
    q_tokens = set(_tokenize_rag(query))
    fresh_chunks: list[dict[str, Any]] = []
    seen_texts: set[str] = set()

    for src in wiki_hits + web_hits:
        title = src.get("title", "Fuente")
        url = src.get("url", "")
        content = src.get("content", "")
        auth = _score_domain_authority(url)
        for ch in _chunk_text_rag(content):
            sig = ch[:90].lower()
            if sig in seen_texts:
                continue
            seen_texts.add(sig)
            fresh_chunks.append({"title": title, "url": url, "text": ch, "auth": auth})

    # Cargar índice propio persistente y actualizar con chunks de fuentes confiables
    index_items = _load_rag_index()
    existing_sigs = {str(it.get("text", ""))[:90].lower() for it in index_items}
    new_items: list[dict[str, Any]] = []
    for fc in fresh_chunks:
        sig = fc["text"][:90].lower()
        if sig not in existing_sigs and fc["auth"] >= 1.0:
            index_items.append(fc)
            new_items.append(fc)
            existing_sigs.add(sig)
    if new_items:
        _save_rag_index(index_items, new_items=new_items)

    # Puntuar candidatos (frescos + índice propio) estilo RAG
    pool_candidates = fresh_chunks + [it for it in index_items if str(it.get("text", ""))[:90].lower() not in seen_texts]
    scored: list[tuple[float, dict[str, Any]]] = []
    q_low = query.lower()
    for item in pool_candidates:
        txt = item.get("text", "")
        if not txt:
            continue
        t_tokens = set(_tokenize_rag(txt + " " + item.get("title", "")))
        if not q_tokens:
            overlap = 0.2
        else:
            overlap = len(q_tokens & t_tokens) / max(1, len(q_tokens))
        if overlap <= 0.0 and item not in fresh_chunks:
            continue
        phrase_bonus = 0.35 if any(tok in txt.lower() for tok in list(q_tokens)[:3]) else 0.0
        fresh_bonus = 0.45 if item in fresh_chunks else 0.0
        score = (overlap * 2.2 + phrase_bonus + fresh_bonus) * float(item.get("auth", 1.0))
        scored.append((score, item))

    scored.sort(key=lambda x: x[0], reverse=True)
    picked: list[dict[str, Any]] = []
    per_source: dict[str, int] = {}
    for _, item in scored:
        src_key = item.get("url") or item.get("title", "")
        if per_source.get(src_key, 0) >= 2:
            continue
        per_source[src_key] = per_source.get(src_key, 0) + 1
        picked.append(item)
        if len(picked) >= top_k:
            break
    return picked


def inspect_uploaded_file(uploaded_file: Any) -> dict[str, Any] | None:
    if uploaded_file is None:
        return None
    fname = getattr(uploaded_file, "name", "archivo")
    ext = fname.rsplit(".", 1)[-1].lower() if "." in fname else ""
    try:
        raw = uploaded_file.getvalue()
    except Exception:
        return None

    if ext in {"png", "jpg", "jpeg", "webp", "bmp"}:
        try:
            from PIL import Image

            img = Image.open(io.BytesIO(raw)).convert("RGB")
            w, h = img.size
            arr = np.asarray(img)
            avg_rgb = arr.mean(axis=(0, 1))
            green_ratio = float(((arr[:, :, 1] > arr[:, :, 0] + 15) & (arr[:, :, 1] > arr[:, :, 2] + 10)).mean())
            red_ratio = float(((arr[:, :, 0] > arr[:, :, 1] + 15) & (arr[:, :, 0] > arr[:, :, 2] + 10)).mean())
            return {
                "type": "image",
                "name": fname,
                "pil": img,
                "content": (
                    f"Imagen `{fname}` ({w}x{h} px) analizada. "
                    f"Brillo promedio RGB=({avg_rgb[0]:.0f}, {avg_rgb[1]:.0f}, {avg_rgb[2]:.0f}). "
                    f"Presión visual verde: {green_ratio:.2%}, presión visual roja: {red_ratio:.2%}."
                ),
            }
        except Exception:
            return {"type": "image", "name": fname, "pil": None, "content": f"Imagen `{fname}` recibida ({len(raw)} bytes)."}

    if ext == "pdf":
        try:
            import pypdf

            reader = pypdf.PdfReader(io.BytesIO(raw))
            pages = [p.extract_text() or "" for p in reader.pages[:10]]
            text = "\n".join(pages).strip()
            return {"type": "document", "name": fname, "content": f"PDF `{fname}` ({len(reader.pages)} páginas):\n{text[:6000]}"}
        except Exception:
            pass

    try:
        txt = raw.decode("utf-8", errors="ignore").strip()
        return {"type": "document", "name": fname, "content": f"Archivo `{fname}`:\n{txt[:6000]}"}
    except Exception:
        return {"type": "document", "name": fname, "content": f"Archivo `{fname}` ({len(raw)} bytes) recibido."}



def _clean_fluid_snippet(text: str) -> str:
    t = re.sub(r"\[\d+\]", "", text or "")
    t = re.sub(r"\s*\([^)]{0,45}en inglés[^)]*\)", "", t, flags=re.I)
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t

def _clean_summary_sentences(text: str, max_sentences: int = 4, max_chars: int = 950) -> str:
    """Extrae las oraciones más informativas evitando relleno o cortes bruscos."""
    flat = re.sub(r"\s+", " ", text).strip()
    sentences = re.split(r"(?<=[.!?])\s+", flat)
    picked: list[str] = []
    total = 0
    for s in sentences:
        s = s.strip()
        if len(s) < 25 or _NOISE_PATTERNS.search(s):
            continue
        if total + len(s) > max_chars and picked:
            break
        picked.append(s)
        total += len(s) + 1
        if len(picked) >= max_sentences:
            break
    return " ".join(picked) if picked else flat[:max_chars]



def ask_perplexity_sonar(
    system_instruction: str,
    user_content: str,
    perplexity_key: str,
    ai_mode: str = "ATLAS 4 Neon",
) -> tuple[str, list[str]]:
    """Consulta Perplexity Sonar / Sonar Pro en tiempo real con citas verificadas."""
    key = (perplexity_key or os.environ.get("PERPLEXITY_API_KEY", "")).strip()
    if not key:
        return "", []
    model_name = "sonar-pro" if ("Carbon" in ai_mode or "Max" in ai_mode or "Hydrogen" in ai_mode) else "sonar"
    try:
        resp = requests.post(
            "https://api.perplexity.ai/chat/completions",
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model_name,
                "messages": [
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": user_content},
                ],
                "temperature": 0.4,
            },
            timeout=18,
        )
        if resp.status_code == 200:
            data = resp.json()
            text = (
                data.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
                .strip()
            )
            cites = []
            for u in (data.get("citations") or [])[:6]:
                if isinstance(u, str) and u.startswith("http"):
                    dom = u.split("/")[2].replace("www.", "")
                    cites.append(f"[{dom}]({u})")
            return text, cites
    except Exception:
        pass
    return "", []


def ask_atlas_mind(
    question: str,
    user_name: str = "amigo",
    uploaded_file: Any = None,
    use_web_knowledge: bool = True,
    gemini_key: str = "",
    perplexity_key: str = "",
    chat_history: list[dict[str, str]] | None = None,
    user_email: str = "",
    market_context: str = "",
    ai_mode: str = "ATLAS 4 Neon",
) -> tuple[str, list[str]]:
    """
    Motor de inteligencia analítica de ATLAS (Rojas Corporation):
    - Lectura cuantitativa de mercados reales en vivo (Spot, Futuros, Forex, Cripto, Índices).
    - Conocimiento profundo en economía, macro, SMC y gestión de riesgo.
    - Investigación paralela multi-fuente en todas las materias del conocimiento.
    - Política estricta anti-alucinación: respuestas concretas, verificadas y sin inventar datos.
    """
    q = (question or "").strip()
    q_low = q.lower()
    sources: list[str] = []
    file_info = inspect_uploaded_file(uploaded_file)

    if any(k in q_low for k in ["quien eres", "quién eres", "que eres", "qué eres", "quien te creo", "quién te creó"]):
        reply = (
            f"¡Hola {user_name}! Soy **ATLAS**, la inteligencia artificial analítica y cuantitativa de **Rojas Corporation**.\n\n"
            "Trabajo con datos reales en tiempo real: leo mercados financieros (Cripto, Forex, Futuros, Acciones y OTC), "
            "aplico estructura institucional (SMC, EMA 20/50/200, RSI, ADX, ATR y gestión 1:1.85), investigo fuentes verificadas "
            "de cualquier disciplina científica o académica, y respondo de forma concreta y fundamentada sin inventar datos."
        )
        return reply, sources

    q_stripped = q_low.strip("!¡?¿., ")
    is_greeting_only = q_stripped in {
        "hola", "hola atlas", "buenos dias", "buenos días", "buenas tardes", "buenas noches",
        "como estas", "cómo estás", "qué tal", "que tal", "hey", "buenas", "atlas",
    }
    is_thanks_or_ack = q_stripped in {
        "gracias", "muchas gracias", "perfecto", "excelente", "genial", "ok", "vale", "listo", "super", "súper", "chevere", "chévere", "bien",
    }

    if is_thanks_or_ack:
        return (
            f"¡Con mucho gusto, {user_name}! Aquí sigo pendiente. ¿Seguimos con ese tema o quieres que revisemos algo nuevo?"
        ), sources

    # Resolver preguntas de seguimiento usando el historial de conversación
    effective_q = q
    followup_cues = (
        "por qué", "por que", "y eso", "explícame más", "explicame mas", "cuéntame más", "cuentame mas",
        "dame un ejemplo", "ejemplo", "y cómo", "y como", "qué más", "que mas", "no entendí", "no entendi", "resúmelo", "resumelo",
    )
    if chat_history and len(q.split()) <= 7 and any(cue in q_low for cue in followup_cues):
        prev_user_msgs = [m["content"] for m in chat_history if m.get("role") == "user" and m.get("content")]
        if prev_user_msgs:
            effective_q = f"{prev_user_msgs[-1]} {q}"
    eff_low = effective_q.lower()

    # 1. Detección y lectura en vivo de mercados reales mencionados en la pregunta
    detected_assets = _detect_tickers_in_query(effective_q)
    live_assets_metrics: list[dict[str, Any]] = []
    if detected_assets:
        with ThreadPoolExecutor(max_workers=len(detected_assets)) as pool:
            futures = [pool.submit(_analyze_single_asset, tk, lbl) for tk, lbl in detected_assets]
            for f in futures:
                res = f.result()
                if res:
                    live_assets_metrics.append(res)
                    sources.append(f"Mercado en vivo: {res['label']} ({res['ticker']})")

    live_market_blocks = [_format_live_market_block(m) for m in live_assets_metrics]
    if market_context:
        live_market_blocks.insert(0, market_context.strip())
    live_market_text = "\n\n".join(live_market_blocks)

    # 2. Base de conocimiento multidisciplinaria (Economía/Trading + Ciencia/Mecánica/Física/Educación)
    econ_trading_kb = _match_economics_trading_knowledge(eff_low)
    universal_kb = _match_universal_knowledge(eff_low)

    # 3. Investigación paralela en la web y enciclopedias (todas las materias)
    web_hits: list[dict[str, str]] = []
    book_hits: list[dict[str, str]] = []
    ddg_hit: dict[str, str] = {}

    if use_web_knowledge and q and not is_greeting_only:
        clean_q = re.sub(
            r"^(oye |atlas |por favor )?(que es|qué es|quien es|quién es|explicame|explícame|enseñame|enséñame|dime sobre|dime que es|dime qué es|"
            r"hablame de|háblame de|investiga sobre|cuentame de|cuéntame de|como funciona|cómo funciona|como se calcula|cómo se calcula|"
            r"cual es|cuál es|para que sirve|para qué sirve|analiza|como esta|cómo está)\s+(un |una |el |la |los |las )?",
            "",
            effective_q.lower(),
        ).strip(" ?¿!¡")
        search_term = clean_q or effective_q
        wants_news = bool(_NEWS_INTENT_RE.search(effective_q))
        pro_queries = _build_pro_subqueries(effective_q, search_term)
        with ThreadPoolExecutor(max_workers=4) as pool:
            f_books = pool.submit(search_world_books, search_term, 4)
            f_web_list = [pool.submit(search_web_sources, pq, 5, wants_news) for pq in pro_queries[:2]]
            f_ddg = pool.submit(search_duckduckgo_instant, search_term)
            book_hits = f_books.result()
            for fw in f_web_list:
                web_hits.extend(fw.result())
            ddg_hit = f_ddg.result()

        for bk in book_hits[:5]:
            sources.append(f"[{bk['title'][:65]}]({bk['url']})")
        for wh in web_hits[:5]:
            sources.append(f"[{wh['title'][:65]}]({wh['url']})")
        if ddg_hit.get("url"):
            sources.append(f"[{ddg_hit.get('heading') or 'Referencia'}]({ddg_hit['url']})")

    rag_chunks = _rag_index_and_retrieve(effective_q, book_hits, web_hits, top_k=6) if (use_web_knowledge and q and not is_greeting_only) else []
    if any(k in q_low for k in ("recuerda que", "aprende que", "aprende esto", "guarda esto", "anota que")):
        try:
            add_memory(user_email or "public@atlas", "Conocimiento Guardado", q[:120], q, outcome="Aprendido", is_global=True)
        except Exception:
            pass
    mem_ctx = get_memory_context_text(user_email or "public@atlas", max_items=22)
    video_kb_ctx = get_video_knowledge_summary(user_email or "public@atlas", max_items=8)

    pplx_key_eff = (perplexity_key or os.environ.get("PERPLEXITY_API_KEY", "")).strip()
    if pplx_key_eff and not (file_info and file_info.get("type") == "image"):
        _pplx_sys = (
            f"Eres ATLAS ({ai_mode}), una inteligencia artificial brillante, fluida y con dominio profundo en TODAS las disciplinas "
            f"(física cuántica, cosmología, filosofía, IA, biología, historia, matemáticas, economía y trading institucional), conversando en español con {user_name}. "
            "Explica conceptos complejos con analogías claras y tono natural, sin sonar robótica. Nunca inventes precios ni cifras; usa los datos en vivo y fuentes verificadas."
        )
        _pplx_ctx: list[str] = []
        if live_market_text:
            _pplx_ctx.append(f"DATOS DE MERCADO EN VIVO:\n{live_market_text}")
        if econ_trading_kb:
            _pplx_ctx.append(f"MARCO TÉCNICO Y ECONÓMICO:\n{econ_trading_kb}")
        if universal_kb:
            _pplx_ctx.append(f"CONOCIMIENTO BASE:\n{universal_kb}")
        if video_kb_ctx:
            _pplx_ctx.append(f"ESTRATEGIAS DE VIDEOS DEL USUARIO:\n{video_kb_ctx}")
        if mem_ctx and "Sin recuerdos" not in mem_ctx:
            _pplx_ctx.append(f"MEMORIA DEL USUARIO:\n{mem_ctx}")
        if chat_history:
            _pplx_ctx.append("HISTORIAL RECIENTE:\n" + "\n".join(f"{m['role']}: {m['content'][:500]}" for m in chat_history[-8:]))
        if file_info and file_info.get("type") == "document":
            _pplx_ctx.append(f"ARCHIVO ADJUNTO:\n{file_info['content'][:3500]}")
        _pplx_ctx.append(f"CONSULTA DE {user_name}: {q}")
        _pplx_ans, _pplx_cites = ask_perplexity_sonar(_pplx_sys, "\n\n".join(_pplx_ctx), pplx_key_eff, ai_mode=ai_mode)
        if _pplx_ans:
            for _c in _pplx_cites:
                if _c not in sources:
                    sources.append(_c)
            return _pplx_ans, sources

    # 4. Motor neural principal (Gemini 2.5 Pro/Flash con protocolo anti-alucinación)
    if gemini_key:
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=gemini_key)
            mode_hint = (
                "MODO CARBON / MAX (ANÁLISIS PROFUNDO): Razona con profundidad multidisciplinaria y rigor institucional, conectando causas, analogías claras, matemática, riesgo e invalidaciones."
                if ("Carbon" in ai_mode or "Max" in ai_mode)
                else (
                    "MODO HYDROGEN (INVESTIGACIÓN Y ENCICLOPEDIA): Explica cualquier disciplina (ciencia, física cuántica, cosmos, filosofía, historia, código) con fluidez natural y ejemplos memorables."
                    if "Hydrogen" in ai_mode
                    else (
                        "MODO FLASH (VELOZ): Respuesta ultra-precisa, ágil y directa al punto."
                        if "Flash" in ai_mode
                        else "MODO NEON (EQUILIBRIO ÉLITE): Combina fluidez conversacional, inteligencia enciclopédica y precisión cuantitativa."
                    )
                )
            )
            system_instruction = (
                f"Eres ATLAS ({ai_mode}), una inteligencia artificial brillante, fluida, carismática y con dominio profundo en TODAS las disciplinas (física cuántica, cosmología, filosofía, IA, biología, historia, matemáticas, economía y trading institucional), conversando en español con {user_name}.\n"
                f"{mode_hint}\n"
                "ESTILO DE VOZ Y PENSAMIENTO FLUIDO:\n"
                "1. NATURALIDAD Y PROFUNDIDAD REAL: Habla como una mente brillante y cercana, nunca como un diccionario rígido ni un reporte robótico. Explica conceptos complejos con analogías vivas y claras (sin perder rigor técnico). Cuando cierre bien la idea, puedes lanzar una pregunta breve o conexión inteligente que invite a seguir pensando.\n"
                "2. CERO ALUCINACIONES: Nunca inventes precios de mercado, porcentajes, noticias, fechas ni citas. Si un dato en vivo o cifra exacta no aparece en el contexto o en Google Search, dilo con honestidad en lugar de rellenar.\n"
                "3. TRADING Y MERCADOS CON RIGOR: Cuando analices activos (Spot, Futuros, Forex, Cripto, OTC), integra los DATOS DE MERCADO EN VIVO (precio en dólares '$XX,XXX USD', EMA 20/50/200, RSI, ADX, ATR, liquidez/SMC y gestión de riesgo 1:1.85) explicando el porqué de cada nivel.\n"
                "4. MEMORIA ACTIVA DE VIDEOS Y REGLAS: Si hay estrategias aprendidas de los videos o reglas guardadas del usuario relevantes, aplícalas activamente y menciónalo con naturalidad.\n"
                "5. PRECIO EXACTO DE EXCHANGE: Si aparece un precio en DATOS DE MERCADO EN VIVO (Binance Spot/Futuros), usa ESE precio exacto; jamás lo reemplaces por cifras viejas de búsquedas web.\n                6. DIRECTO AL PUNTO: Arranca respondiendo desde la primera frase sin saludos repetitivos ni relleno."
            )

            ctx_parts: list[str] = []
            if live_market_text:
                ctx_parts.append(
                "PROTOCOLO COMITÉ MULTI-AGENTE (SPOT/FUTUROS): Evalúa 1) Estructura SMC + Barrida de Liquidez, "
                "2) Order Flow / MTF / Funding / OI, 3) Crítico Anti-Trampas (¿hay agotamiento o choque contra techo/piso?), "
                "4) Gestión de Riesgo (invalidación estructural + apalancamiento seguro).\n"
                f"DATOS DE MERCADO EN VIVO (VERIFICADOS - USA EXACTAMENTE ESTOS PRECIOS, NUNCA PRECIOS VIEJOS DE NOTICIAS):\n{live_market_text}"
            )
            if econ_trading_kb:
                ctx_parts.append(f"MARCO TÉCNICO Y ECONÓMICO DE REFERENCIA:\n{econ_trading_kb}")
            if universal_kb:
                ctx_parts.append(f"CONOCIMIENTO BASE MULTIDISCIPLINARIO:\n{universal_kb}")
            if video_kb_ctx:
                ctx_parts.append(f"CONOCIMIENTO APRENDIDO DE VIDEOS DEL USUARIO (APLÍCALO ACTIVAMENTE AL ANALIZAR):\n{video_kb_ctx}")
            if mem_ctx and "Sin recuerdos" not in mem_ctx:
                ctx_parts.append(f"Memoria aprendida en la Nube Global:\n{mem_ctx}")
            if chat_history:
                ctx_parts.append("Historial reciente de conversación (recuerda todo el contexto):\n" + "\n".join(f"{m['role']}: {m['content'][:650]}" for m in chat_history[-12:]))
            if rag_chunks:
                rag_txt = "\n".join(f"[{i}] ({rc['title']}): {rc['text']}" for i, rc in enumerate(rag_chunks, 1))
                ctx_parts.append(f"DOCUMENTOS RECUPERADOS POR RAG (Índice de Calidad + Búsqueda Pro):\n{rag_txt}")
            elif book_hits:
                ctx_parts.append("Libros del Mundo:\n" + "\n\n".join(f"### {b['title']}\n{b['content'][:1600]}" for b in book_hits))
            if ddg_hit and ddg_hit.get("text"):
                ctx_parts.append(f"Resumen directo: {ddg_hit['text']}")
            if file_info and file_info.get("type") == "document":
                ctx_parts.append(f"Archivo adjunto:\n{file_info['content']}")
            ctx_parts.append(f"Consulta de {user_name}: {q or 'Analiza con rigor el archivo o imagen adjunta.'}")

            contents: Any = "\n\n".join(ctx_parts)
            if file_info and file_info.get("type") == "image" and file_info.get("pil") is not None:
                contents = [contents, file_info["pil"]]

            ans = None
            _model_chain = (
                [("gemini-2.5-pro", True), ("gemini-2.5-flash", True), ("gemini-2.5-flash", False), ("gemini-2.0-flash", False)]
                if ("Carbon" in ai_mode or "Max" in ai_mode)
                else [("gemini-2.5-flash", True), ("gemini-2.5-flash", False), ("gemini-2.0-flash", False)]
            )
            for _mdl, _use_search in _model_chain:
                try:
                    _cfg_kw = {"system_instruction": system_instruction, "temperature": 0.45}
                    if _use_search:
                        _cfg_kw["tools"] = [types.Tool(google_search=types.GoogleSearch())]
                    ans = client.models.generate_content(
                        model=_mdl,
                        contents=contents,
                        config=types.GenerateContentConfig(**_cfg_kw),
                    )
                    if ans and getattr(ans, "text", None):
                        break
                except Exception:
                    continue
            if ans and ans.text:
                try:
                    cands = getattr(ans, "candidates", None) or []
                    if cands:
                        gm = getattr(cands[0], "grounding_metadata", None)
                        for gc in (getattr(gm, "grounding_chunks", None) or [])[:5]:
                            web = getattr(gc, "web", None)
                            if web and getattr(web, "uri", None):
                                g_title = (getattr(web, "title", None) or "Google").strip()[:60]
                                g_uri = web.uri.strip()
                                sources.append(f"[{g_title}]({g_uri})")
                except Exception:
                    pass
                return ans.text.strip(), sources
        except Exception:
            pass

    # 5. Síntesis autónoma local estructurada y sin alucinaciones (si no hay API externa)
    sections: list[str] = []

    if file_info:
        sections.append(f"**Análisis del archivo `{file_info['name']}`:**\n\n{file_info['content'][:2200]}")

    math_res = _eval_math_expr(q)
    if math_res is not None:
        val_str = f"{int(math_res)}" if math_res.is_integer() else f"{math_res:,.6f}".rstrip("0").rstrip(".")
        sections.append(f"**Cálculo exacto:** `{q}` = **{val_str}**")

    if live_market_text:
        sections.append(live_market_text)

    if econ_trading_kb:
        sections.append(econ_trading_kb)

    if universal_kb:
        sections.append(universal_kb)

    # Síntesis fluida en modo autónomo (priorizando conocimiento estructurado + Wikipedia ES + libros + RAG limpio)
    def_parts: list[str] = []
    if book_hits:
        intro_book = _clean_fluid_snippet(_clean_summary_sentences(book_hits[0]["content"], max_sentences=3, max_chars=600))
        if intro_book:
            def_parts.append(intro_book)
    elif ddg_hit and ddg_hit.get("text"):
        def_parts.append(_clean_fluid_snippet(ddg_hit["text"]))

    if rag_chunks:
        for rc in rag_chunks[:3]:
            txt = _clean_fluid_snippet(rc["text"])
            if txt and len(txt) > 50 and txt[:45].lower() not in " ".join(def_parts + sections).lower():
                def_parts.append(txt)
            if len(def_parts) >= 3:
                break

    if def_parts:
        sections.append("\n\n".join(def_parts[:3]))

    if not sections:
        if is_greeting_only or any(g in q_low for g in ["hola", "buenos dias", "buenos días", "buenas tardes", "buenas noches"]):
            sections.append(
                f"¡Hola {user_name}, ATLAS aquí! Qué bueno conversar contigo. Cuéntame, ¿qué quieres explorar hoy? "
                "Podemos hablar de física cuántica, cosmos, filosofía, inteligencia artificial, historia, matemáticas o revisar cómo van los mercados en dólares."
            )
        else:
            sections.append(
                f"No logré traer suficientes datos verificados en línea sobre '{q}' en este instante. "
                "Si me das un poco más de contexto o el término clave, lo investigamos y te lo explico claro y directo."
            )

    return "\n\n".join(sections), sources
