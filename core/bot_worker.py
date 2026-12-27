"""Trabajador de señales + simulación DEMO de ATLAS (v153).

Persiste los BOTs en SQLite (data/atlas_bots.db) y los analiza en un hilo
daemon del servidor: sigue trabajando aunque el usuario cierre la pestaña,
mientras el proceso esté despierto.

Qué hace cada BOT "En marcha" (v153):
1. Espera una VELA NUEVA CERRADA de su temporalidad (anti-repaint).
2. El motor especialista (core/bot_engine.py) puntúa la confluencia
   multi-factor y multi-temporalidad. Sin gate superado -> ESPERAR.
3. Con señal COMPRAR/VENDER:
   - Cuenta DEMO: abre una operación SIMULADA (paper) con importe real de la
     configuración y vencimiento elegido. Al vencer se liquida con el precio
     real de mercado y se actualiza ops/P&L/win-rate/cierres del BOT.
     Esto es simulación etiquetada como tal; nunca se presenta como orden real.
   - Cuenta REAL: solo genera y registra la señal. La ejecución automática en
     el broker requiere mantener la conexión del broker en la sesión web
     (las credenciales SSID viven solo en memoria por seguridad); el worker
     NO inventa ejecuciones ni P/L en REAL.
4. Guardarraíles: pérdida máxima diaria, 1 operación simulada abierta a la
   vez, cooldown hasta la siguiente vela, martingala opcional con pasos.

Si el hosting duerme el proceso, el hilo se detiene y se reanuda al despertar
recuperando los BOTs guardados. Para 24/7 garantizado hace falta un proceso
siempre encendido (VPS/servidor dedicado).
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent


def _resolve_bots_dir() -> Path:
    primary = _ROOT / "data"
    try:
        primary.mkdir(parents=True, exist_ok=True)
        probe = primary / ".atlas_bots_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return primary
    except Exception:
        fallback = Path(tempfile.gettempdir()) / "atlas_bots"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


_DATA_DIR = _resolve_bots_dir()
_DB_PATH = _DATA_DIR / "atlas_bots.db"
_HEARTBEAT = _DATA_DIR / "bot_worker_heartbeat.txt"

_WORKER_FIELDS = (
    "ops", "pnl", "wr", "closes", "signals", "signals_day", "pending",
    "last_signal", "last_detail", "last_score", "last_candle_ts",
    "last_candle_epoch", "last_check_ts", "last_refreshed",
    "mg_level", "next_stake", "pnl_day", "pnl_day_stamp",
    "_wins_total", "_decided_total",
)

_lock = threading.Lock()
_thread: threading.Thread | None = None

TF_SECONDS = {
    "1 min": 60, "1m": 60, "2 min": 120, "2m": 120, "5 min": 300, "5m": 300,
    "15 min": 900, "15m": 900, "30 min": 1800, "30m": 1800, "1H": 3600, "1h": 3600,
}
HTF_SECONDS = {60: 300, 120: 900, 300: 900, 900: 3600, 1800: 3600, 3600: 14400}
EXPIRY_SECONDS = {"1 min": 60, "2 min": 120, "5 min": 300, "15 min": 900, "30 min": 1800, "1 h": 3600}
LOOP_SLEEP = 8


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
    """Reemplaza el conjunto de BOTs del usuario por la lista de la sesión.

    v153: no pisa el progreso del worker (ops/pnl/señales) con copias viejas
    de la sesión: fusiona conservando los campos operativos más recientes
    ya guardados en BD cuando el BOT guardado lleva más actividad."""
    try:
        now = time.time()
        existing = {str(b.get("id")): b for b in load_bots(owner)}
        merged = []
        for b in bots:
            old = existing.get(str(b.get("id")))
            if old is not None:
                for k in _WORKER_FIELDS:
                    if old.get(k) is None:
                        continue
                    if k in ("ops", "signals", "_wins_total", "_decided_total"):
                        if b.get(k) is None or _as_float(old.get(k), 0) >= _as_float(b.get(k), 0):
                            b[k] = old[k]
                    elif b.get(k) is None or old.get(k) != b.get(k):
                        # estado/config manda la sesión; actividad/métricas manda el worker
                        b[k] = old[k]
            merged.append(b)
        with _connect() as conn:
            conn.execute("DELETE FROM bots WHERE owner = ?", (owner,))
            for b in merged:
                conn.execute(
                    "INSERT OR REPLACE INTO bots (owner, bot_id, payload, updated) VALUES (?, ?, ?, ?)",
                    (owner, str(b.get("id", "")), json.dumps(b, ensure_ascii=False), now),
                )
            conn.commit()
    except Exception:
        pass


def _as_float(v, default=0.0) -> float:
    try:
        return float(v)
    except Exception:
        return default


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


def _save_worker_state(owner: str, bot: dict, force_attention: bool = False) -> None:
    """Guarda solo los campos operativos del worker sin pisar cambios de la UI ni resucitar BOTs borrados."""
    bot_id = str(bot.get("id", ""))
    if not bot_id:
        return
    try:
        with _connect() as conn:
            row = conn.execute(
                "SELECT payload FROM bots WHERE owner = ? AND bot_id = ?",
                (owner, bot_id),
            ).fetchone()
            if row is None:
                # El usuario borró el BOT mientras se descargaban velas: no resucitarlo.
                return
            current = json.loads(row[0])
            for k in _WORKER_FIELDS:
                if k in bot:
                    current[k] = bot[k]
            if force_attention and current.get("estado") == "En marcha":
                current["estado"] = "Atención"
            conn.execute(
                "UPDATE bots SET payload = ?, updated = ? WHERE owner = ? AND bot_id = ?",
                (json.dumps(current, ensure_ascii=False), time.time(), owner, bot_id),
            )
            conn.commit()
    except Exception:
        pass


def _log_signal(owner: str, bot_id: str, signal: str, detail: str) -> None:
    try:
        with _connect() as conn:
            conn.execute(
                "INSERT INTO bot_signals (owner, bot_id, ts, signal, detail) VALUES (?, ?, ?, ?, ?)",
                (owner, bot_id, time.time(), signal, detail[:500]),
            )
            conn.execute(
                "DELETE FROM bot_signals WHERE id NOT IN (SELECT id FROM bot_signals ORDER BY id DESC LIMIT 5000)"
            )
            conn.commit()
    except Exception:
        pass


def get_recent_signals(owner: str, bot_id: str, limit: int = 12) -> list[dict]:
    try:
        with _connect() as conn:
            rows = conn.execute(
                "SELECT ts, signal, detail FROM bot_signals WHERE owner=? AND bot_id=? ORDER BY id DESC LIMIT ?",
                (owner, bot_id, int(limit)),
            ).fetchall()
        return [{"ts": r[0], "signal": r[1], "detail": r[2]} for r in rows]
    except Exception:
        return []


def worker_status() -> dict:
    alive = _thread is not None and _thread.is_alive()
    last_beat = 0.0
    try:
        last_beat = float(_HEARTBEAT.read_text().strip() or 0)
    except Exception:
        last_beat = 0.0
    age = (time.time() - last_beat) if last_beat else None
    return {"running": alive, "heartbeat_age_s": age}


# ---------------------------------------------------------------- simulación

def _today_stamp() -> str:
    return time.strftime("%Y-%m-%d")


def _roll_day(bot: dict) -> None:
    if bot.get("pnl_day_stamp") != _today_stamp():
        bot["pnl_day_stamp"] = _today_stamp()
        bot["pnl_day"] = 0.0
        bot["signals_day"] = 0


def settle_pending(bot: dict, current_price: float, now: float) -> dict | None:
    """Liquida la operación simulada vencida con precio real. Devuelve el cierre."""
    pend = bot.get("pending")
    if not pend or current_price <= 0 or now < float(pend.get("expiry_ts", 0)):
        return None
    entry = float(pend.get("entry_price", 0) or 0)
    stake = float(pend.get("stake", bot.get("stake", 5)) or 5)
    payout = float(bot.get("payout_pct", 80) or 80) / 100.0
    direction = pend.get("direction", "")
    if entry <= 0:
        bot["pending"] = None
        return None
    won = (direction == "COMPRAR" and current_price > entry) or (direction == "VENDER" and current_price < entry)
    tied = current_price == entry
    if tied:
        pnl = 0.0
    elif won:
        pnl = round(stake * payout, 2)
    else:
        pnl = round(-stake, 2)
    _roll_day(bot)
    bot["ops"] = int(bot.get("ops", 0) or 0) + 1
    bot["pnl"] = round(float(bot.get("pnl", 0) or 0) + pnl, 2)
    bot["pnl_day"] = round(float(bot.get("pnl_day", 0) or 0) + pnl, 2)
    closes = list(bot.get("closes") or [])
    closes.append(pnl)
    bot["closes"] = closes[-30:]
    # winrate histórico completo si llevamos contador
    bot["_wins_total"] = int(bot.get("_wins_total", 0) or 0) + (1 if won and not tied else 0)
    bot["_decided_total"] = int(bot.get("_decided_total", 0) or 0) + (0 if tied else 1)
    if bot["_decided_total"] > 0:
        bot["wr"] = round(bot["_wins_total"] / bot["_decided_total"] * 100.0, 1)
    # martingala
    mg = str(bot.get("mg", "Desactivada"))
    steps = int(bot.get("mg_steps", 0) or 0)
    mult = float(bot.get("mg_mult", 2.0) or 2.0)
    base_stake = float(bot.get("stake", 5) or 5)
    lvl = int(bot.get("mg_level", 0) or 0)
    if mg == "Tras perder" and not won and not tied and steps > 0:
        lvl = min(lvl + 1, steps)
        bot["next_stake"] = round(base_stake * (mult ** lvl), 2)
    elif mg == "Tras ganar" and won and steps > 0:
        lvl = min(lvl + 1, steps)
        bot["next_stake"] = round(base_stake * (mult ** lvl), 2)
    else:
        lvl = 0
        bot["next_stake"] = base_stake
    bot["mg_level"] = lvl
    bot["pending"] = None
    bot["last_signal"] = f"{'ACIERTO' if won and not tied else ('EMPATE' if tied else 'FALLO')} · {time.strftime('%H:%M', time.localtime(now))}"
    bot["last_detail"] = (
        f"Simulación DEMO liquidada: {direction} {pend.get('pair','')} entrada {entry} -> cierre {current_price} "
        f"· importe ${stake:,.2f} · P/L {pnl:+.2f} USD (payout {payout*100:.0f}%)"
    )
    return {"pnl": pnl, "won": won, "tied": tied}


def _open_paper(bot: dict, signal: str, price: float, now: float, detail: str) -> None:
    expiry_s = EXPIRY_SECONDS.get(str(bot.get("vencimiento", "5 min")), 300)
    stake = float(bot.get("next_stake") or bot.get("stake", 5) or 5)
    bot["pending"] = {
        "direction": signal,
        "entry_price": float(price),
        "stake": stake,
        "open_ts": now,
        "expiry_ts": now + expiry_s,
        "pair": str(bot.get("par", "")),
        "detail": detail[:300],
    }


def _evaluate(bot: dict):
    """Devuelve (resultado_motor, precio_actual, fuente) usando velas cerradas."""
    from core.bot_engine import HTF_SECONDS as _HTF, TF_SECONDS as _TF, evaluate, fetch_candles

    tf_s = _TF.get(str(bot.get("tf", "5 min")), 300)
    df, price, source, err = fetch_candles(str(bot.get("par", "BTCUSDT")), tf_s)
    if df is None:
        return {"signal": "ESPERAR", "score": 0.0, "detail": err or "Sin datos", "candle_ts": ""}, price, source
    htf_s = _HTF.get(tf_s, 900)
    df_htf = None
    if htf_s != tf_s:
        try:
            df_htf, _, _, _ = fetch_candles(str(bot.get("par", "BTCUSDT")), htf_s, limit=200)
        except Exception:
            df_htf = None
    # Umbral adaptativo (v154): con historial real suficiente, el BOT se vuelve
    # más exigente si va mal y apenas afloja si va bien. Sin historial: base.
    _decided = int(bot.get("_decided_total", 0) or 0)
    _wr_bot = bot.get("wr")
    _thr = None
    if _decided >= 20 and _wr_bot is not None:
        _thr = 0.68 if float(_wr_bot) < 45 else (0.57 if float(_wr_bot) >= 58 else 0.60)
    res = evaluate(df, str(bot.get("estrategia", "Atlas Auto · Ensemble")), df_htf, min_score=_thr)
    if _thr is not None:
        res["detail"] = f"{res.get('detail','')} · umbral adaptativo {_thr*100:.0f} (WR {_wr_bot}% en {_decided} ops)"
    res["_source"] = source
    return res, price, source


def _process_bot(owner: str, bot: dict, now: float) -> None:
    _roll_day(bot)
    tf_s = TF_SECONDS.get(str(bot.get("tf", "5 min")), 300)
    # 1) liquidar simulación vencida (necesita precio actual; se busca barato)
    from core.bot_engine import fetch_candles
    price_now = 0.0
    pend = bot.get("pending")
    if pend and now >= float(pend.get("expiry_ts", 0)):
        try:
            _df, price_now, _src, _err = fetch_candles(str(bot.get("par", "BTCUSDT")), tf_s, limit=80)
        except Exception:
            price_now = 0.0
        if price_now > 0:
            closed = settle_pending(bot, price_now, now)
            if closed is not None:
                _log_signal(owner, str(bot.get("id", "")), "CIERRE DEMO", bot.get("last_detail", ""))
                _save_worker_state(owner, bot)
                return  # un paso por ciclo: orden y calma

    # Evitar saturar APIs (Binance/Yahoo) si la vela actual todavía no ha cerrado
    last_epoch = _as_float(bot.get("last_candle_epoch"), 0.0)
    last_check = _as_float(bot.get("last_check_ts"), 0.0)
    if last_check > 0:
        if last_epoch > 0 and now < (last_epoch + 2 * tf_s + 2):
            return
        if last_epoch <= 0 and (now - last_check) < min(30, max(15, tf_s // 2)):
            return

    # 2) evaluar solo con vela cerrada nueva (o primera vez tras activar)
    try:
        res, price, source = _evaluate(bot)
    except Exception as exc:
        bot["last_signal"] = f"ESPERAR · {time.strftime('%H:%M', time.localtime(now))}"
        bot["last_detail"] = f"Motor sin datos: {type(exc).__name__}"
        bot["last_check_ts"] = now
        _save_worker_state(owner, bot)
        return
    candle_ts = str(res.get("candle_ts", ""))
    candle_epoch = _as_float(res.get("candle_epoch"), 0.0)
    bot["last_check_ts"] = now
    bot["last_score"] = res.get("score", 0)
    bot["last_refreshed"] = time.strftime("%H:%M:%S", time.localtime(now))
    src_txt = res.get("_source") or source or ""
    if candle_ts and candle_ts == str(bot.get("last_candle_ts", "")) and bot.get("last_candle_ts"):
        # misma vela cerrada: no repetir señal ni gastar cómputo
        if candle_epoch > 0:
            bot["last_candle_epoch"] = candle_epoch
        _save_worker_state(owner, bot)
        return
    bot["last_candle_ts"] = candle_ts
    if candle_epoch > 0:
        bot["last_candle_epoch"] = candle_epoch
    signal = res.get("signal", "ESPERAR")
    detail = f"{res.get('detail','')} · {src_txt} · vela {candle_ts}".strip(" ·")

    # guardarraíl de pérdida diaria (solo simulación DEMO acumula P/L aquí)
    max_loss = float(bot.get("maxloss", 0) or 0)
    if signal in ("COMPRAR", "VENDER") and max_loss > 0 and float(bot.get("pnl_day", 0) or 0) <= -max_loss:
        bot["estado"] = "Atención"
        bot["last_signal"] = f"ESPERAR · {time.strftime('%H:%M', time.localtime(now))}"
        bot["last_detail"] = f"Pérdida máxima diaria alcanzada (${abs(float(bot.get('pnl_day',0))):,.2f}). BOT en Atención: revísalo y reactívalo si quieres seguir."
        _log_signal(owner, str(bot.get("id", "")), "ESPERAR", bot["last_detail"])
        _save_worker_state(owner, bot, force_attention=True)
        return

    bot["signals"] = int(bot.get("signals", 0) or 0)
    bot["signals_day"] = int(bot.get("signals_day", 0) or 0)
    if signal in ("COMPRAR", "VENDER"):
        bot["signals"] += 1
        bot["signals_day"] += 1
        bot["last_signal"] = f"{signal} · {time.strftime('%H:%M', time.localtime(now))}"
        is_demo = str(bot.get("cuenta", "DEMO")).upper() == "DEMO"
        if is_demo and not bot.get("pending"):
            if price > 0:
                _open_paper(bot, signal, float(price), now, detail)
                detail += " · Operación SIMULADA DEMO abierta (vence según tu configuración)"
            else:
                detail += " · Señal DEMO sin precio para abrir simulación"
        elif not is_demo:
            detail += " · Cuenta REAL: señal registrada. Ejecución en broker solo con la sesión web conectada (SSID en memoria); no se inventa ninguna orden."
        else:
            detail += " · Ya hay una simulación abierta; se espera su liquidación"
        bot["last_detail"] = detail
        _log_signal(owner, str(bot.get("id", "")), signal, detail)
    else:
        bot["last_signal"] = f"ESPERAR · {time.strftime('%H:%M', time.localtime(now))}"
        bot["last_detail"] = detail
        _log_signal(owner, str(bot.get("id", "")), "ESPERAR", detail)
    _save_worker_state(owner, bot)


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
                try:
                    _process_bot(owner, bot, now)
                except Exception:
                    continue
        except Exception:
            pass
        time.sleep(LOOP_SLEEP)


def start_worker() -> bool:
    """Arranca el hilo daemon una sola vez por proceso. Devuelve True si quedó vivo."""
    global _thread
    with _lock:
        if _thread is not None and _thread.is_alive():
            return True
        _thread = threading.Thread(target=_worker_loop, name="atlas-bot-worker", daemon=True)
        _thread.start()
        return _thread.is_alive()
