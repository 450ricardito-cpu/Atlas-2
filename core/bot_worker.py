"""Trabajador de señales en segundo plano de ATLAS (v136).

Persiste los BOTs en SQLite (data/atlas_bots.db) y los analiza en un hilo
daemon del proceso del servidor: sigue trabajando aunque el usuario cierre
la pestaña del navegador, mientras el proceso del servidor siga despierto.

Honestidad operativa:
- Este hilo SOLO genera y registra señales (gate de precisión), no ejecuta
  órdenes en el broker ni inventa P/L. La ejecución autónoma en broker
  requiere la conexión activa de la plataforma.
- Si el hosting duerme el proceso (ej. Streamlit Community Cloud tras
  inactividad), el hilo se detiene y se reanuda al despertar el servidor,
  recuperando los BOTs guardados. Para garantía 24/7 se necesita un
  proceso siempre encendido.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_DB_PATH = _ROOT / "data" / "atlas_bots.db"
_HEARTBEAT = _ROOT / "data" / "bot_worker_heartbeat.txt"

_lock = threading.Lock()
_thread: threading.Thread | None = None

_INTERVAL_SECONDS = {
    "1 min": 60, "1m": 60, "2 min": 120, "2m": 120, "5 min": 300, "5m": 300,
    "15 min": 900, "15m": 900, "30 min": 1800, "30m": 1800, "1H": 3600, "1h": 3600,
}

_YF_INTERVAL = {
    "1 min": "1m", "1m": "1m", "2 min": "2m", "2m": "2m", "5 min": "5m", "5m": "5m",
    "15 min": "15m", "15m": "15m", "30 min": "30m", "30m": "30m", "1H": "60m", "1h": "60m",
}


def _connect() -> sqlite3.Connection:
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_DB_PATH, timeout=15)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS bots (owner TEXT NOT NULL, bot_id TEXT NOT NULL, "
        "payload TEXT NOT NULL, updated REAL NOT NULL, PRIMARY KEY (owner, bot_id))"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS bot_signals (id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "owner TEXT NOT NULL, bot_id TEXT NOT NULL, ts REAL NOT NULL, "
        "signal TEXT NOT NULL, detail TEXT NOT NULL)"
    )
    return conn


def load_bots(owner: str) -> list[dict]:
    try:
        with _connect() as conn:
            rows = conn.execute(
                "SELECT payload FROM bots WHERE owner = ? ORDER BY updated ASC", (owner,)
            ).fetchall()
        return [json.loads(r[0]) for r in rows]
    except Exception:
        return []


def sync_bots(owner: str, bots: list[dict]) -> None:
    """Reemplaza el conjunto de BOTs del usuario por la lista de la sesión."""
    try:
        now = time.time()
        with _connect() as conn:
            conn.execute("DELETE FROM bots WHERE owner = ?", (owner,))
            for b in bots:
                conn.execute(
                    "INSERT OR REPLACE INTO bots (owner, bot_id, payload, updated) VALUES (?, ?, ?, ?)",
                    (owner, str(b.get("id", "")), json.dumps(b, ensure_ascii=False), now),
                )
            conn.commit()
    except Exception:
        pass


def _all_running_bots() -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    try:
        with _connect() as conn:
            rows = conn.execute("SELECT owner, payload FROM bots").fetchall()
        for owner, payload in rows:
            try:
                b = json.loads(payload)
            except Exception:
                continue
            if b.get("estado") == "En marcha":
                out.append((owner, b))
    except Exception:
        pass
    return out


def _save_one(owner: str, bot: dict) -> None:
    try:
        with _connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO bots (owner, bot_id, payload, updated) VALUES (?, ?, ?, ?)",
                (owner, str(bot.get("id", "")), json.dumps(bot, ensure_ascii=False), time.time()),
            )
            conn.commit()
    except Exception:
        pass


def _log_signal(owner: str, bot_id: str, signal: str, detail: str) -> None:
    try:
        with _connect() as conn:
            conn.execute(
                "INSERT INTO bot_signals (owner, bot_id, ts, signal, detail) VALUES (?, ?, ?, ?, ?)",
                (owner, bot_id, time.time(), signal, detail[:300]),
            )
            conn.execute(
                "DELETE FROM bot_signals WHERE id NOT IN (SELECT id FROM bot_signals ORDER BY id DESC LIMIT 2000)"
            )
            conn.commit()
    except Exception:
        pass


def worker_status() -> dict:
    """Estado del hilo para mostrar en la interfaz."""
    alive = _thread is not None and _thread.is_alive()
    last_beat = 0.0
    try:
        last_beat = float(_HEARTBEAT.read_text().strip() or 0)
    except Exception:
        last_beat = 0.0
    age = (time.time() - last_beat) if last_beat else None
    return {"running": alive, "heartbeat_age_s": age}


def _yf_ticker(pair: str) -> str:
    p = (pair or "").upper().strip().replace("-OTC", "").replace("/", "")
    if p.endswith("USDT"):
        return p[:-4] + "-USD"
    if p.endswith("USD") and len(p) > 3:
        return p[:-3] + "=X"
    return p or "BTC-USD"


def _evaluate_signal(bot: dict) -> tuple[str, str]:
    """Gate de precisión simplificado pero exigente: tendencia + RSI + MACD alineados."""
    try:
        import pandas as pd
    except Exception as exc:  # pragma: no cover
        return "ESPERAR", f"Motor de datos no disponible ({type(exc).__name__})"
    ticker = _yf_ticker(str(bot.get("par", "BTCUSDT")))
    tf = str(bot.get("tf", "5 min"))
    interval = _YF_INTERVAL.get(tf, "5m")
    period = "5d" if interval in ("1m", "2m", "5m", "15m") else "60d"
    close = None
    try:
        import yfinance as yf
        df = yf.download(ticker, period=period, interval=interval, progress=False, threads=False)
        if df is not None and len(df) >= 60:
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = [c[0] for c in df.columns]
            close = df["Close"].astype(float)
    except Exception:
        close = None
    if close is None or len(close) < 60:
        # Respaldo sin clave: velas públicas de Binance para pares cripto.
        try:
            import requests as _rq
            _sym = ticker.replace("-USD", "USDT").replace("=X", "USDT")
            _resp = _rq.get("https://api.binance.com/api/v3/klines", params={"symbol": _sym, "interval": interval, "limit": 300}, timeout=12)
            _rows = _resp.json() if _resp.status_code == 200 else []
            if isinstance(_rows, list) and len(_rows) >= 60:
                close = pd.Series([float(r[4]) for r in _rows], dtype=float)
        except Exception:
            close = None
    if close is None or len(close) < 60:
        return "ESPERAR", f"Datos insuficientes en {ticker} ({interval})"
    try:
        ema20 = close.ewm(span=20, adjust=False).mean().iloc[-1]
        ema50 = close.ewm(span=50, adjust=False).mean().iloc[-1]
        last = float(close.iloc[-1])
        delta = close.diff()
        gain = delta.clip(lower=0).rolling(14).mean().iloc[-1]
        loss = (-delta.clip(upper=0)).rolling(14).mean().iloc[-1]
        rsi = 100 - (100 / (1 + (gain / loss if loss and loss > 0 else 0))) if loss != 0 else 50.0
        ema12 = close.ewm(span=12, adjust=False).mean()
        ema26 = close.ewm(span=26, adjust=False).mean()
        macd_hist = float((ema12 - ema26).iloc[-1] - (ema12 - ema26).ewm(span=9, adjust=False).mean().iloc[-1])
        if last > ema20 > ema50 and 50 <= rsi <= 72 and macd_hist > 0:
            return "COMPRAR", f"{ticker} {interval} · RSI {rsi:.0f} · EMA20>EMA50 · MACD+"
        if last < ema20 < ema50 and 28 <= rsi <= 50 and macd_hist < 0:
            return "VENDER", f"{ticker} {interval} · RSI {rsi:.0f} · EMA20<EMA50 · MACD-"
        return "ESPERAR", f"Sin alineación completa en {ticker} ({interval}) · RSI {rsi:.0f}"
    except Exception as exc:
        return "ESPERAR", f"Sin datos en {ticker}: {type(exc).__name__}"


def _worker_loop() -> None:
    while True:
        try:
            _HEARTBEAT.parent.mkdir(parents=True, exist_ok=True)
            _HEARTBEAT.write_text(str(time.time()))
        except Exception:
            pass
        try:
            now = time.time()
            for owner, bot in _all_running_bots():
                tf = str(bot.get("tf", "5 min"))
                due_in = _INTERVAL_SECONDS.get(tf, 300)
                last_check = float(bot.get("last_check_ts", 0) or 0)
                if now - last_check < max(30, due_in // 2):
                    continue
                signal, detail = _evaluate_signal(bot)
                bot["last_check_ts"] = now
                bot["last_signal"] = f"{signal} · {time.strftime('%H:%M', time.localtime(now))}"
                bot["last_detail"] = detail
                _save_one(owner, bot)
                _log_signal(owner, str(bot.get("id", "")), signal, detail)
        except Exception:
            pass
        time.sleep(15)


def start_worker() -> bool:
    """Arranca el hilo daemon una sola vez por proceso. Devuelve True si quedó vivo."""
    global _thread
    with _lock:
        if _thread is not None and _thread.is_alive():
            return True
        _thread = threading.Thread(target=_worker_loop, name="atlas-bot-worker", daemon=True)
        _thread.start()
        return _thread.is_alive()
