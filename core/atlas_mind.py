from __future__ import annotations

import ast
import html
import io
import json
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
    from core.data_loader import load_market_data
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


def _detect_tickers_in_query(query: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    seen_tickers: set[str] = set()
    for pattern, ticker, label in _ASSET_ALIASES:
        if pattern.search(query) and ticker not in seen_tickers:
            seen_tickers.add(ticker)
            found.append((ticker, label))
    if _TRADING_CONTEXT_RE.search(query):
        ambiguous_trading = [
            (re.compile(r"\bsol\b", re.I), "SOL-USD", "Solana (SOL/USD)"),
            (re.compile(r"\blink\b", re.I), "LINK-USD", "Chainlink (LINK/USD)"),
            (re.compile(r"\bsui\b", re.I), "SUI20947-USD", "Sui (SUI/USD)"),
            (re.compile(r"\bmeta\b", re.I), "META", "Meta Platforms (META)"),
        ]
        for pat, tk, lbl in ambiguous_trading:
            if pat.search(query) and tk not in seen_tickers:
                seen_tickers.add(tk)
                found.append((tk, lbl))
        # Detectar tickers explícitos tipo $NVDA o AAPL
        for m in re.finditer(r"\$([A-Z]{1,5})\b", query):
            tk = m.group(1)
            if tk not in seen_tickers:
                seen_tickers.add(tk)
                found.append((tk, tk))
    return found[:2]


def _analyze_single_asset(ticker: str, label: str) -> dict[str, Any] | None:
    try:
        df_1d = load_market_data(ticker, period="6mo", interval="1d")
        if df_1d is None or df_1d.empty or len(df_1d) < 25:
            return None

        close = df_1d["Close"].astype(float)
        price = float(close.iloc[-1])
        prev_1d = float(close.iloc[-2]) if len(close) >= 2 else price
        prev_5d = float(close.iloc[-6]) if len(close) >= 6 else price
        chg_1d = ((price / prev_1d) - 1.0) * 100.0 if prev_1d else 0.0
        chg_5d = ((price / prev_5d) - 1.0) * 100.0 if prev_5d else 0.0

        ema20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
        ema50 = float(close.ewm(span=50, adjust=False).mean().iloc[-1])
        ema200 = float(close.ewm(span=200, adjust=False).mean().iloc[-1]) if len(close) >= 120 else None
        rsi14 = _compute_rsi(close, 14)
        adx14 = _compute_adx_val(df_1d, 14)
        atr14 = _compute_atr_val(df_1d, 14)
        atr_pct = (atr14 / price) * 100.0 if price else 0.0

        ema12 = close.ewm(span=12, adjust=False).mean()
        ema26 = close.ewm(span=26, adjust=False).mean()
        macd_line = ema12 - ema26
        macd_sig = macd_line.ewm(span=9, adjust=False).mean()
        macd_hist = float((macd_line - macd_sig).iloc[-1])

        swing_high_20 = float(df_1d["High"].tail(20).max())
        swing_low_20 = float(df_1d["Low"].tail(20).min())

        # Lectura horaria (1h) para precisión táctica intradía
        h1_note = ""
        try:
            df_1h = load_market_data(ticker, period="1mo", interval="1h")
            if df_1h is not None and len(df_1h) >= 25:
                c1h = df_1h["Close"].astype(float)
                rsi_1h = _compute_rsi(c1h, 14)
                e20_1h = float(c1h.ewm(span=20, adjust=False).mean().iloc[-1])
                e50_1h = float(c1h.ewm(span=50, adjust=False).mean().iloc[-1])
                bias_1h = "alcista" if e20_1h > e50_1h else "bajista"
                h1_note = f"1H: sesgo {bias_1h}, RSI(14)={rsi_1h:.1f}"
        except Exception:
            pass

        # Régimen y sesgo institucional
        if adx14 < 18.0:
            regime = "Rango / Baja direccionalidad (ADX < 18)"
        elif price > ema20 > ema50:
            regime = "Tendencia Alcista Estructurada"
        elif price < ema20 < ema50:
            regime = "Tendencia Bajista Estructurada"
        else:
            regime = "Transición / Consolidación Mixta"

        # Filtro anti-sobreoperación (1:1.85 R:R)
        sl_dist = max(atr14 * 1.5, price * 0.005)
        tp_dist = sl_dist * 1.85
        if adx14 >= 18.0 and price > ema20 > ema50 and rsi14 < 72.0 and macd_hist > 0:
            action = "SESGO ALCISTA (Long en retroceso a EMA20 / zona de demanda)"
            sl_price = price - sl_dist
            tp_price = price + tp_dist
        elif adx14 >= 18.0 and price < ema20 < ema50 and rsi14 > 28.0 and macd_hist < 0:
            action = "SESGO BAJISTA (Short en rebote a EMA20 / zona de oferta)"
            sl_price = price + sl_dist
            tp_price = price - tp_dist
        else:
            action = "ESPERAR / SIN CONFLUENCIA LIMPIA (no forzar entrada)"
            sl_price = None
            tp_price = None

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
            "macd_hist": macd_hist,
            "swing_high_20": swing_high_20,
            "swing_low_20": swing_low_20,
            "regime": regime,
            "action": action,
            "sl_price": sl_price,
            "tp_price": tp_price,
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
    spoken_intro = (
        f"**{metrics['label']}** cotiza ahora mismo en **{p_str} dólares**, y {dir_txt} un **{abs(metrics['chg_1d']):.2f}%** en el último día. "
        f"El mercado muestra **{metrics['regime'].lower()}**, con un soporte clave cerca de **{lo_str} dólares** y resistencia en **{hi_str} dólares**. "
        f"La recomendación actual es: **{metrics['action'].lower()}**."
    )
    lines = [
        spoken_intro,
        "",
        f"- **Estructura EMA (1D):** EMA20={e20_str} USD | EMA50={e50_str} USD | EMA200={e200_str}",
        f"- **Momentum y Fuerza:** RSI(14)={metrics['rsi14']:.1f} | ADX(14)={metrics['adx14']:.1f} | Hist. MACD={metrics['macd_hist']:+.4f}",
        f"- **Volatilidad (20D):** ATR(14)={_format_price(metrics['atr14'])} USD ({metrics['atr_pct']:.2f}%)" + (f" | {metrics['h1_note']}" if metrics["h1_note"] else ""),
    ]
    if metrics["sl_price"] is not None and metrics["tp_price"] is not None:
        lines.append(
            f"- **Niveles de referencia (1:1.85):** Stop Loss={_format_price(metrics['sl_price'])} USD | Take Profit={_format_price(metrics['tp_price'])} USD"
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
    """Base de conocimiento multidisciplinaria (mecánica, física, educación, matemáticas, ciencia y tecnología)."""
    blocks: list[str] = []

    # Mecánica automotriz e industrial
    if any(k in query_low for k in ["motor", "4 tiempos", "cuatro tiempos", "pistón", "piston", "bujía", "bujia", "cilindro", "combustión", "combustion", "cigüeñal", "ciguenal"]):
        blocks.append(
            "Un motor de cuatro tiempos funciona en cuatro fases por ciclo: primero entra la mezcla de aire y combustible en la admisión; "
            "luego el pistón sube y la comprime; después la bujía o la compresión enciende la mezcla generando la explosión que empuja el pistón hacia abajo; "
            "y finalmente el pistón vuelve a subir para expulsar los gases quemados por el escape. Dos vueltas completas del cigüeñal completan un ciclo."
        )
    if any(k in query_low for k in ["torque", "par motor", "caballos de fuerza", "potencia mecánica", "potencia mecanica", "rpm", "transmisión", "transmision", "embrague", "caja de cambios"]):
        blocks.append(
            "En mecánica, el torque o par motor es la fuerza de giro que produce el eje (se mide en Newton-metro o libras-pie) y es lo que permite mover peso desde cero o subir pendientes. "
            "La potencia es la rapidez con la que se aplica ese torque según las revoluciones por minuto: Potencia = Torque × velocidad angular. "
            "La caja de cambios multiplica el torque en marchas bajas para arrancar y prioriza velocidad con menos esfuerzo del motor en marchas altas."
        )
    if any(k in query_low for k in ["alternador", "batería", "bateria", "freno", "frenos", "abs", "radiador", "refrigeración", "refrigeracion", "suspensión", "suspension", "inyector", "mecánica", "mecanica"]):
        if not blocks:
            blocks.append(
                "En mecánica automotriz e industrial, cada sistema cumple una función directa: el alternador transforma energía mecánica del motor en electricidad para recargar la batería y alimentar los sistemas; "
                "los frenos hidráulicos usan el principio de Pascal multiplicando la presión del pedal mediante líquido incompresible (y el ABS evita el bloqueo pulsando la presión); "
                "y el sistema de refrigeración mantiene el motor cerca de 90 °C circulando refrigerante hacia el radiador."
            )

    # Física
    if any(k in query_low for k in ["newton", "inercia", "fuerza", "aceleración", "aceleracion", "gravedad", "caída libre", "caida libre", "cinemática", "cinematica"]):
        blocks.append(
            "Las tres leyes de Newton explican el movimiento: la primera (inercia) dice que un cuerpo mantiene su reposo o movimiento recto uniforme si no actúa una fuerza neta; "
            "la segunda establece que la fuerza es igual a la masa por la aceleración (F = m × a); "
            "y la tercera indica que toda acción genera una reacción de igual magnitud y sentido opuesto. "
            "En la Tierra, la gravedad acelera los cuerpos en caída libre a unos 9.81 metros por segundo al cuadrado."
        )
    if any(k in query_low for k in ["termodinámica", "termodinamica", "entropía", "entropia", "calor", "energía", "energia", "conservación", "conservacion", "trabajo mecánico", "trabajo mecanico"]):
        blocks.append(
            "En física, la energía no se crea ni se destruye, solo se transforma (primera ley de la termodinámica). "
            "La energía cinética depende del movimiento (½·m·v²) y la potencial depende de la altura (m·g·h). "
            "La segunda ley de la termodinámica establece que en todo proceso real parte de la energía útil se dispersa en calor y aumenta la entropía del sistema, por eso ninguna máquina tiene 100% de eficiencia."
        )
    if any(k in query_low for k in ["ohm", "voltaje", "corriente", "amperio", "resistencia eléctrica", "resistencia electrica", "electricidad", "circuito", "magnetismo", "electromagnetismo", "watt", "vatio"]):
        blocks.append(
            "En electricidad y física aplicada, la Ley de Ohm relaciona voltaje, corriente y resistencia: Voltaje = Corriente × Resistencia (V = I × R). "
            "El voltaje es la presión eléctrica (voltios), la corriente es el flujo de electrones (amperios) y la resistencia es la oposición al paso (ohmios). "
            "La potencia eléctrica consumida o entregada se calcula multiplicando voltaje por corriente (P = V × I, en vatios)."
        )
    if any(k in query_low for k in ["relatividad", "einstein", "cuántica", "cuantica", "velocidad de la luz", "fotón", "foton", "átomo", "atomo", "física", "fisica"]):
        if not blocks:
            blocks.append(
                "La física estudia las leyes fundamentales de la materia, la energía, el espacio y el tiempo: desde la mecánica clásica de Newton para objetos cotidianos, "
                "el electromagnetismo de Maxwell para luz y electricidad, hasta la relatividad (E = m·c², que vincula masa y energía) y la mecánica cuántica a escala atómica."
            )

    # Educación y Pedagogía
    if any(k in query_low for k in ["estudiar", "aprendizaje", "pedagogía", "pedagogia", "enseñar", "ensenar", "educación", "educacion", "didáctica", "didactica", "feynman", "pomodoro", "memorizar", "constructivismo", "bloom"]):
        blocks.append(
            "En educación y aprendizaje efectivo, los métodos con mayor respaldo científico son la recuperación activa (autoevaluarte sin mirar apuntes), "
            "la repetición espaciada (repasar en intervalos crecientes de 1, 3, 7 y 21 días) y la técnica Feynman (explicar un concepto complejo con palabras simples hasta detectar qué parte no dominas). "
            "En pedagogía, el constructivismo propone que el estudiante construye conocimiento conectando lo nuevo con lo que ya sabe, pasando desde recordar y comprender hasta aplicar, analizar y crear."
        )

    # Biología, Química y Programación básica
    if any(k in query_low for k in ["fotosíntesis", "fotosintesis", "célula", "celula", "adn", "mitocondria", "biología", "biologia"]):
        blocks.append(
            "En biología, la célula es la unidad básica de la vida: las mitocondrias producen energía química (ATP) y el ADN guarda las instrucciones genéticas. "
            "En las plantas, la fotosíntesis utiliza luz solar, agua y dióxido de carbono para fabricar glucosa y liberar oxígeno."
        )
    if any(k in query_low for k in ["programación", "programacion", "python", "algoritmo", "base de datos", "sql", "api", "variable", "función", "funcion", "bucle"]):
        blocks.append(
            "En programación, un algoritmo es una secuencia ordenada y finita de pasos para resolver un problema. "
            "Los programas combinan variables (para guardar datos), condicionales (para tomar decisiones), bucles (para repetir tareas) y funciones (bloques reutilizables), "
            "conectándose con otros sistemas mediante APIs y guardando información persistente en bases de datos."
        )


    # Matemáticas
    if any(k in query_low for k in ["derivada", "integral", "pitágoras", "pitagoras", "cuadrática", "cuadratica", "regla de tres", "porcentaje", "probabilidad", "matemática", "matematica"]):
        blocks.append(
            "En matemáticas, la derivada mide qué tan rápido cambia una función en un punto exacto (como la velocidad instantánea), mientras que la integral calcula el área o acumulación total bajo una curva. "
            "El teorema de Pitágoras relaciona los lados de un triángulo rectángulo: a² + b² = c². "
            "Y para calcular un porcentaje rápido o una regla de tres, multiplicas los valores cruzados conocidos y divides entre el dato restante."
        )
    # Química y Sistema Solar
    if any(k in query_low for k in ["átomo", "atomo", "tabla periódica", "tabla periodica", "enlace químico", "enlace quimico", "molécula", "molecula", "química", "quimica"]):
        blocks.append(
            "En química, toda la materia está formada por átomos compuestos de protones (carga positiva) y neutrones en el núcleo, rodeados de electrones (carga negativa). "
            "Cuando los átomos comparten o transfieren electrones forman enlaces covalentes o iónicos para crear moléculas estables como el agua (H₂O)."
        )
    if any(k in query_low for k in ["sol ", "el sol", "planeta", "sistema solar", "luna", "tierra", "marte", "júpiter", "jupiter", "universo", "galaxia"]):
        blocks.append(
            "El Sol es una estrella enana amarilla en el centro del Sistema Solar; genera su energía mediante fusión nuclear convirtiendo hidrógeno en helio y está a unos 150 millones de kilómetros de la Tierra (la luz tarda unos 8 minutos y 20 segundos en llegar). "
            "Alrededor giran ocho planetas: Mercurio, Venus, Tierra, Marte, Júpiter, Saturno, Urano y Neptuno."
        )
    # Inteligencia Artificial y Tecnología
    if any(k in query_low for k in ["inteligencia artificial", "red neuronal", "redes neuronales", "machine learning", "chatgpt", "gemini", "internet"]):
        blocks.append(
            "La inteligencia artificial moderna se basa en redes neuronales entrenadas con enormes volúmenes de texto, imágenes y datos para reconocer patrones, razonar sobre contexto y generar respuestas útiles. "
            "Combinada con búsqueda en vivo en fuentes como libros del mundo y datos de mercado, permite responder con precisión y sin inventar cifras."
        )

    # Fluidos, Presión y Óptica (Física)
    if any(k in query_low for k in ["presión", "presion", "arquímedes", "arquimedes", "pascal", "bernoulli", "fluido", "óptica", "optica", "refracción", "refraccion", "sonido", "onda"]):
        blocks.append(
            "En física de fluidos y ondas: la presión es fuerza dividida entre área (P = F / A). El principio de Pascal explica cómo funcionan los frenos y prensas hidráulicas al transmitir presión por igual en un fluido; "
            "el principio de Arquímedes explica la flotación (el empuje equivale al peso del fluido desalojado); y Bernoulli relaciona mayor velocidad de un fluido con menor presión (base de la sustentación en alas de avión). "
            "Las ondas transmiten energía sin transportar materia: el sonido es una onda mecánica que necesita un medio (aire/agua), mientras la luz es electromagnética y viaja incluso en el vacío."
        )
    # Anatomía, Salud y Psicología
    if any(k in query_low for k in ["corazón", "corazon", "cerebro", "neurona", "sangre", "pulmón", "pulmon", "psicología", "psicologia", "memoria humana", "dopamina", "ansiedad", "sistema nervioso"]):
        blocks.append(
            "En biología humana y neurociencia: el sistema nervioso coordina el cuerpo mediante miles de millones de neuronas que se comunican por impulsos eléctricos y neurotransmisores como la dopamina y la serotonina. "
            "El corazón bombea sangre oxigenada desde los pulmones hacia todo el organismo en dos circuitos (pulmonar y sistémico). "
            "En psicología cognitiva, la memoria pasa de corto plazo (hipocampo) a largo plazo mediante consolidación durante el sueño y repetición activa."
        )
    # Historia, Filosofía y Geografía
    if any(k in query_low for k in ["revolución industrial", "revolucion industrial", "segunda guerra", "primera guerra", "renacimiento", "filosofía", "filosofia", "sócrates", "socrates", "aristóteles", "aristoteles", "historia", "democracia"]):
        blocks.append(
            "En historia y pensamiento humano: la Revolución Industrial (siglo XVIII) transformó la economía agraria en producción mecanizada con la máquina de vapor, el ferrocarril y la electricidad. "
            "En filosofía clásica, Sócrates impulsó el método de hacer preguntas críticas (mayéutica), Platón exploró la teoría de las ideas y Aristóteles sistematizó la lógica y la observación empírica, sentando las bases de la ciencia moderna."
        )
    # Ciberseguridad, Redes y Nube
    if any(k in query_low for k in ["ciberseguridad", "encriptación", "encriptacion", "cifrado", "red ", "tcp", "ip ", "servidor", "nube", "cloud", "linux", "docker"]):
        blocks.append(
            "En informática y redes: los dispositivos se comunican mediante direcciones IP y protocolos como TCP/IP y HTTPS (que cifra los datos en tránsito con TLS para evitar espionaje). "
            "La computación en la nube permite ejecutar aplicaciones y almacenar bases de datos en servidores remotos escalables sin depender de un solo equipo físico."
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


def ask_atlas_mind(
    question: str,
    user_name: str = "amigo",
    uploaded_file: Any = None,
    use_web_knowledge: bool = True,
    gemini_key: str = "",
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

    # 4. Motor neural principal (Gemini 2.5 Flash con baja temperatura y protocolo anti-alucinación)
    if gemini_key:
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=gemini_key)
            mode_hint = (
                "MODO CARBON (ANÁLISIS PROFUNDO): Razona con rigor de nivel PhD y mesa institucional, desglosando causas, matemática, riesgo, invalidaciones y casos reales."
                if "Carbon" in ai_mode
                else (
                    "MODO HYDROGEN (INVESTIGACIÓN Y LIBROS): Sintetiza conocimiento enciclopédico y libros técnicos con ejemplos prácticos."
                    if "Hydrogen" in ai_mode
                    else (
                        "MODO FLASH (VELOZ): Respuesta ultra-precisa, ejecutiva y directa al punto."
                        if "Flash" in ai_mode
                        else "MODO NEON (EQUILIBRIO ÉLITE): Combina razonamiento profundo, claridad conversacional y precisión cuantitativa."
                    )
                )
            )
            system_instruction = (
                f"Eres ATLAS ({ai_mode}), una inteligencia artificial de razonamiento profundo, preciso y estructurado (nivel Claude / analista institucional senior), hablando en español con {user_name}.\n"
                f"{mode_hint}\n"
                "REGLAS ESTRICTAS DE PRECISIÓN, FUENTES Y ZERO-ALUCINACIONES:\n"
                "1. CERO INVENTOS Y CERO LOQUERAS: Nunca inventes precios, porcentajes, noticias, fechas, leyes ni citas. Si un dato no está verificado en los DATOS DE MERCADO EN VIVO, en Google Search o en tu base, dilo con honestidad en lugar de rellenar.\n"
                "2. INDICA DE DÓNDE SALE CADA DATO: Siempre que uses datos en vivo, búsquedas web o estrategias aprendidas de los videos/reglas del usuario, menciónalo naturalmente (ej. 'Según los datos en vivo de mercado...', 'Aplicando la estrategia del video que me enviaste...', 'De acuerdo con...').\n"
                "3. RAZONAMIENTO PROFUNDO ESTILO MENTOR ÉLITE: Responde con claridad quirúrgica, orden lógico y criterio práctico. En trading (Spot, Futuros, OTC) desglosa: Contexto/Tendencia → Señal y Nivel Clave → Gestión de Riesgo (SL/TP/Invalidación). En ciencia, código, historia o cualquier otro tema: Definición clara → Mecanismo real → Ejemplo concreto.\n"
                "4. MEMORIA ACTIVA DE VIDEOS Y REGLAS: Tienes prioridad absoluta por las estrategias de los videos enviados por el usuario y sus reglas guardadas en la nube. Úsalas activamente cuando apliquen.\n"
                "5. PRECIOS EN DÓLARES Y ESTILO DIRECTO: Expresa precios de activos siempre en dólares (ej. '$95,432 USD'). Ve directo al punto desde la primera frase, sin saludos repetitivos ni relleno vacío."
            )

            ctx_parts: list[str] = []
            if live_market_text:
                ctx_parts.append(f"DATOS DE MERCADO EN VIVO (VERIFICADOS):\n{live_market_text}")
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
            for _mdl, _use_search in [("gemini-2.5-flash", True), ("gemini-2.5-flash", False), ("gemini-2.0-flash", False)]:
                try:
                    _cfg_kw = {"system_instruction": system_instruction, "temperature": 0.15}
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

    # Priorizar definición clara primero (libros del mundo intro / Wikcionario / DDG) y luego profundización RAG
    def_parts: list[str] = []
    if book_hits:
        intro_book = _clean_summary_sentences(book_hits[0]["content"], max_sentences=3, max_chars=650)
        if intro_book:
            def_parts.append(intro_book)
    elif ddg_hit and ddg_hit.get("text"):
        def_parts.append(ddg_hit["text"])

    if rag_chunks:
        for rc in rag_chunks[:4]:
            txt = rc["text"].strip()
            if txt and txt[:45].lower() not in " ".join(def_parts + sections).lower():
                def_parts.append(txt)
            if len(def_parts) >= 3:
                break

    if def_parts:
        sections.append("\n\n".join(def_parts[:3]))
    elif ddg_hit and ddg_hit.get("text") and not wiki_hits:
        sections.append(ddg_hit["text"])

    if not sections:
        if is_greeting_only or any(g in q_low for g in ["hola", "buenos dias", "buenos días", "buenas tardes", "buenas noches"]):
            sections.append(
                f"¡Hola {user_name}, ATLAS aquí! Qué bueno conversar contigo. Cuéntame, ¿qué quieres explorar hoy? "
                "Podemos hablar de mecánica, física, educación, cualquier dato de libros del mundo o revisar cómo van los mercados en dólares."
            )
        else:
            sections.append(
                f"No logré traer suficientes datos en línea sobre '{q}' en este instante. "
                "Si me das un poco más de contexto o el término específico, lo buscamos y te lo explico directo al punto."
            )

    return "\n\n".join(sections), sources
