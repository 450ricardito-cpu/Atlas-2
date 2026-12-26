import re
import sqlite3
import tempfile
from pathlib import Path

from core.supabase_store import is_supabase_configured, sb_insert, sb_select, sb_update


def _resolve_memory_db_path() -> Path:
    primary = Path(__file__).resolve().parent.parent / "data" / "users.db"
    try:
        primary.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(primary, timeout=5) as c:
            c.execute("CREATE TABLE IF NOT EXISTS _ping (x INTEGER)")
        return primary
    except Exception:
        fallback = Path(tempfile.gettempdir()) / "atlas_users.db"
        fallback.parent.mkdir(parents=True, exist_ok=True)
        return fallback


DB_PATH = _resolve_memory_db_path()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=15)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.OperationalError:
        pass
    return conn


def init_memory_db():
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS atlas_memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_email TEXT NOT NULL,
                category TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                outcome TEXT DEFAULT 'pendiente',
                is_global INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS trade_operations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_email TEXT NOT NULL,
                market_mode TEXT NOT NULL,
                asset TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                direction TEXT NOT NULL,
                entry_price REAL DEFAULT 0.0,
                stop_loss REAL DEFAULT 0.0,
                take_profit REAL DEFAULT 0.0,
                confidence INTEGER DEFAULT 0,
                candle_timing TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                outcome TEXT DEFAULT 'pendiente',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        try:
            conn.execute("ALTER TABLE atlas_memory ADD COLUMN is_global INTEGER DEFAULT 1")
        except sqlite3.OperationalError:
            pass


def add_memory(
    user_email: str,
    category: str,
    title: str,
    content: str,
    outcome: str = "pendiente",
    is_global: bool = True,
) -> int:
    init_memory_db()
    clean_email = (user_email or "anonimo@atlas").strip().lower()
    if is_supabase_configured():
        sb_insert(
            "atlas_memory",
            {
                "user_email": clean_email,
                "category": category,
                "title": title[:140],
                "content": content[:2000],
                "outcome": outcome,
                "is_global": 1 if is_global else 0,
            },
        )
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO atlas_memory (user_email, category, title, content, outcome, is_global) VALUES (?, ?, ?, ?, ?, ?)",
            (clean_email, category, title[:140], content[:2000], outcome, 1 if is_global else 0),
        )
        return int(cur.lastrowid)


def update_memory_outcome(memory_id: int, outcome: str):
    init_memory_db()
    if is_supabase_configured():
        sb_update("atlas_memory", {"outcome": outcome}, {"id": f"eq.{memory_id}"})
    with _connect() as conn:
        conn.execute("UPDATE atlas_memory SET outcome = ? WHERE id = ?", (outcome, memory_id))


def log_trade_operation(
    user_email: str,
    market_mode: str,
    asset: str,
    timeframe: str,
    direction: str,
    entry_price: float = 0.0,
    stop_loss: float = 0.0,
    take_profit: float = 0.0,
    confidence: int = 0,
    candle_timing: str = "",
    notes: str = "",
) -> int:
    """Guarda cada operación en tabla dedicada (SQLite + Supabase/atlas_memory) para que nunca se pierda."""
    init_memory_db()
    clean_email = (user_email or "anonimo@atlas").strip().lower()
    with _connect() as conn:
        # Evitar duplicados idénticos en los últimos 90 segundos
        dup = conn.execute(
            """
            SELECT id FROM trade_operations
            WHERE user_email = ? AND asset = ? AND direction = ? AND timeframe = ?
              AND created_at >= datetime('now', '-90 seconds')
            ORDER BY id DESC LIMIT 1
            """,
            (clean_email, asset[:40], direction[:30], timeframe[:20]),
        ).fetchone()
        if dup:
            return int(dup[0])
        cur = conn.execute(
            """
            INSERT INTO trade_operations
            (user_email, market_mode, asset, timeframe, direction, entry_price, stop_loss, take_profit, confidence, candle_timing, notes, outcome)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pendiente')
            """,
            (
                clean_email,
                market_mode[:30],
                asset[:40],
                timeframe[:20],
                direction[:30],
                float(entry_price or 0.0),
                float(stop_loss or 0.0),
                float(take_profit or 0.0),
                int(confidence or 0),
                candle_timing[:180],
                notes[:600],
            ),
        )
        op_id = int(cur.lastrowid)

    # Respaldo automático en atlas_memory (sincronizado con Supabase) para que nunca se pierda entre reinicios
    summary = (
        f"[{market_mode}] {asset} ({timeframe}) -> {direction} | Confianza: {confidence}%"
        + (f" | Entrada: {entry_price:.6g} | SL: {stop_loss:.6g} | TP: {take_profit:.6g}" if entry_price else "")
        + (f" | Vela: {candle_timing}" if candle_timing else "")
    )
    add_memory(clean_email, f"Operación {market_mode}", f"{asset} · {direction}", summary, outcome="pendiente", is_global=True)
    return op_id


def get_trade_history(user_email: str, limit: int = 40) -> list[dict]:
    init_memory_db()
    clean_email = (user_email or "").strip().lower()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT id, market_mode, asset, timeframe, direction, entry_price, stop_loss, take_profit,
                   confidence, candle_timing, notes, outcome, created_at
            FROM trade_operations
            WHERE user_email = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (clean_email, limit),
        ).fetchall()
    res = [
        {
            "id": r[0],
            "market_mode": r[1],
            "asset": r[2],
            "timeframe": r[3],
            "direction": r[4],
            "entry_price": r[5],
            "stop_loss": r[6],
            "take_profit": r[7],
            "confidence": r[8],
            "candle_timing": r[9],
            "notes": r[10],
            "outcome": r[11],
            "created_at": r[12],
        }
        for r in rows
    ]
    if not res and is_supabase_configured() and clean_email:
        sb_ops = sb_select(
            "atlas_memory",
            {
                "user_email": f"eq.{clean_email}",
                "category": "like.Operaci*",
                "order": "id.desc",
                "limit": str(limit),
            },
        ) or []
        for s in sb_ops:
            raw_title = str(s.get("title", "") or "")
            asset_part, dir_part = raw_title, ""
            if "·" in raw_title:
                asset_part, dir_part = [p.strip() for p in raw_title.split("·", 1)]
            res.append({
                "id": s.get("id", 0),
                "market_mode": (s.get("category") or "Operación").replace("Operación ", ""),
                "asset": asset_part,
                "timeframe": "",
                "direction": dir_part or str(s.get("outcome", "pendiente")),
                "entry_price": 0.0,
                "stop_loss": 0.0,
                "take_profit": 0.0,
                "confidence": 0,
                "candle_timing": "",
                "notes": s.get("content", ""),
                "outcome": s.get("outcome", "pendiente"),
                "created_at": s.get("created_at", ""),
            })
    return res


def get_memories(user_email: str, limit: int = 80) -> list[dict]:
    clean_email = (user_email or "").strip().lower()
    sb_rows = []
    if is_supabase_configured() and clean_email:
        sb_rows = sb_select(
            "atlas_memory",
            {
                "user_email": f"eq.{clean_email}",
                "order": "id.desc",
                "limit": str(limit),
            },
        ) or []
    init_memory_db()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT id, category, title, content, outcome, created_at, user_email
            FROM atlas_memory
            WHERE user_email = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (clean_email, limit),
        ).fetchall()
    local_rows = [
        {
            "id": r[0],
            "category": r[1],
            "title": r[2],
            "content": r[3],
            "outcome": r[4],
            "created_at": r[5],
            "user_email": r[6],
        }
        for r in rows
    ]
    sb_rows = [r for r in sb_rows if r.get("category") != "CuentaATLAS"]
    if not sb_rows:
        return [r for r in local_rows if r.get("category") != "CuentaATLAS"]
    seen = {(r.get("title", ""), r.get("content", "")[:80]) for r in sb_rows}
    merged = list(sb_rows)
    for lr in local_rows:
        key = (lr.get("title", ""), lr.get("content", "")[:80])
        if key not in seen:
            seen.add(key)
            merged.append(lr)
    return merged[:limit]


def get_global_memories(limit: int = 80) -> list[dict]:
    sb_rows = []
    if is_supabase_configured():
        sb_rows = sb_select(
            "atlas_memory",
            {
                "is_global": "eq.1",
                "order": "id.desc",
                "limit": str(limit),
            },
        ) or []
    init_memory_db()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT id, category, title, content, outcome, created_at, user_email
            FROM atlas_memory
            WHERE COALESCE(is_global, 1) = 1
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    local_rows = [
        {
            "id": r[0],
            "category": r[1],
            "title": r[2],
            "content": r[3],
            "outcome": r[4],
            "created_at": r[5],
            "user_email": r[6],
        }
        for r in rows
    ]
    sb_rows = [r for r in sb_rows if r.get("category") != "CuentaATLAS"]
    if not sb_rows:
        return [r for r in local_rows if r.get("category") != "CuentaATLAS"]
    seen = {(r.get("title", ""), r.get("content", "")[:80]) for r in sb_rows}
    merged = list(sb_rows)
    for lr in local_rows:
        key = (lr.get("title", ""), lr.get("content", "")[:80])
        if key not in seen:
            seen.add(key)
            merged.append(lr)
    return merged[:limit]


def get_global_stats() -> tuple[int, int, int]:
    if is_supabase_configured():
        sb_rows = sb_select("atlas_memory", {"is_global": "eq.1", "order": "id.desc", "limit": "500"})
        if sb_rows:
            total = len(sb_rows)
            users = len({(r.get("user_email") or "").strip().lower() for r in sb_rows if r.get("user_email")})
            wins = sum(1 for r in sb_rows if r.get("outcome") == "Acertó")
            return total, max(1, users), wins
    init_memory_db()
    with _connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM atlas_memory WHERE COALESCE(is_global, 1) = 1").fetchone()[0]
        users = conn.execute("SELECT COUNT(DISTINCT user_email) FROM atlas_memory WHERE COALESCE(is_global, 1) = 1").fetchone()[0]
        wins = conn.execute("SELECT COUNT(*) FROM atlas_memory WHERE COALESCE(is_global, 1) = 1 AND outcome = 'Acertó'").fetchone()[0]
    return int(total), int(users), int(wins)


def _priority_knowledge_items(user_email: str, max_items: int = 24) -> list[dict]:
    """Prioriza SIEMPRE reglas enseñadas, videos estudiados, aciertos y fallos previos antes que logs genéricos."""
    personal = get_memories(user_email, limit=80) if user_email else []
    global_items = get_global_memories(limit=80)

    priority_cats = {"Regla Usuario", "Estudio Video", "Conocimiento Guardado"}
    rules_and_videos = []
    outcomes = []
    recent = []
    seen_keys = set()

    for it in personal + global_items:
        key = (it.get("category", ""), it.get("title", ""), (it.get("content", "") or "")[:70])
        if key in seen_keys:
            continue
        seen_keys.add(key)
        cat = it.get("category", "")
        if cat == "CuentaATLAS":
            continue
        out = it.get("outcome", "")
        if cat in priority_cats:
            rules_and_videos.append(it)
        elif out in ("Acertó", "Falló"):
            outcomes.append(it)
        else:
            recent.append(it)

    combined = rules_and_videos[: max_items - 6] + outcomes[:6] + recent
    return combined[:max_items]


def get_memory_context_text(user_email: str, max_items: int = 20) -> str:
    combined = _priority_knowledge_items(user_email, max_items=max_items)
    if not combined:
        return "Sin recuerdos previos todavía."
    lines = []
    for it in combined:
        scope = "Personal" if user_email and (it.get("user_email") or "").lower() == user_email.strip().lower() else "Global"
        lines.append(f"- [{scope} | {it['category']}] {it['title']} ({it['outcome']}): {(it['content'] or '')[:320]}")
    return "\n".join(lines)


def extract_trading_rules_flags(user_email: str, ticker: str = "") -> dict:
    """Convierte las reglas, videos y aciertos/fallos guardados en filtros ejecutables para el cerebro técnico."""
    items = _priority_knowledge_items(user_email, max_items=30)
    full_blob = " ".join(
        f"{it.get('title', '')} {it.get('content', '')}".lower()
        for it in items
        if it.get("category") in ("Regla Usuario", "Estudio Video", "Conocimiento Guardado")
        or it.get("outcome") in ("Acertó", "Falló")
    )
    flags = {
        "strict_ema": bool(re.search(r"ema\s*(50|200)|contra\s*tendencia|a\s*favor\s*de\s*tendencia", full_blob)),
        "require_volume": bool(re.search(r"volumen|sin\s*volumen|falsa\s*ruptura|fakeout", full_blob)),
        "avoid_range": bool(re.search(r"rango|lateral|consolidaci[oó]n|adx|sin\s*fuerza", full_blob)),
        "require_wick_or_sr": bool(re.search(r"mecha|rechazo|soporte|resistencia|pin\s*bar|envolvente", full_blob)),
        "active_rules_count": sum(1 for it in items if it.get("category") in ("Regla Usuario", "Estudio Video", "Conocimiento Guardado")),
        "applied_labels": [],
    }
    if flags["strict_ema"]:
        flags["applied_labels"].append("Filtro EMA/Tendencia")
    if flags["require_volume"]:
        flags["applied_labels"].append("Confirmación de Volumen")
    if flags["avoid_range"]:
        flags["applied_labels"].append("Evitar Rango Lateral")
    if flags["require_wick_or_sr"]:
        flags["applied_labels"].append("Soporte/Resistencia y Mechas")
    return flags


def get_video_knowledge_summary(user_email: str, max_items: int = 10) -> str:
    """Devuelve específicamente las estrategias, reglas y patrones aprendidos de los videos enviados por el usuario."""
    personal = get_memories(user_email, limit=80) if user_email else []
    global_items = get_global_memories(limit=80)
    seen = set()
    vids = []
    for it in personal + global_items:
        if it.get("category") != "Estudio Video":
            continue
        key = (it.get("title", ""), (it.get("content", "") or "")[:80])
        if key in seen:
            continue
        seen.add(key)
        vids.append(f"- [{it.get('title', 'Video')}] {(it.get('content') or '')[:450]}")
        if len(vids) >= max_items:
            break
    return "\n".join(vids)


def update_last_trade_outcome(user_email: str, market_mode: str, outcome: str) -> None:
    init_memory_db()
    clean_email = (user_email or "anonimo@atlas").strip().lower()
    with _connect() as conn:
        row = conn.execute(
            "SELECT id FROM trade_operations WHERE user_email = ? AND market_mode = ? ORDER BY id DESC LIMIT 1",
            (clean_email, market_mode),
        ).fetchone()
        if row:
            conn.execute("UPDATE trade_operations SET outcome = ? WHERE id = ?", (outcome, row[0]))


def export_knowledge_json(user_email: str) -> str:
    import json as _json
    personal = get_memories(user_email, limit=250) if user_email else []
    global_items = get_global_memories(limit=250)
    seen = set()
    out = []
    for it in personal + global_items:
        if it.get("category") == "CuentaATLAS":
            continue
        k = (it.get("category", ""), it.get("title", ""), (it.get("content", "") or "")[:90])
        if k in seen:
            continue
        seen.add(k)
        out.append({
            "category": it.get("category", "Aprendido"),
            "title": it.get("title", ""),
            "content": it.get("content", ""),
            "outcome": it.get("outcome", "Aprendido"),
            "is_global": 1 if it.get("category") in ("Estudio Video", "Regla Usuario", "Error Aprendido", "Conocimiento Guardado") else 0,
        })
    return _json.dumps(out, ensure_ascii=False, indent=2)


def import_knowledge_json(user_email: str, raw_json: str) -> int:
    import json as _json
    items = _json.loads(raw_json)
    if not isinstance(items, list):
        return 0
    existing = get_memories(user_email, limit=300) + get_global_memories(limit=300)
    seen = {(it.get("category", ""), it.get("title", ""), (it.get("content", "") or "")[:90]) for it in existing}
    added = 0
    for it in items:
        if not isinstance(it, dict):
            continue
        cat = str(it.get("category") or "Aprendido")
        title = str(it.get("title") or "Conocimiento")
        content = str(it.get("content") or "")
        if not content.strip():
            continue
        k = (cat, title, content[:90])
        if k in seen:
            continue
        seen.add(k)
        add_memory(user_email, cat, title, content, outcome=str(it.get("outcome") or "Aprendido"), is_global=bool(it.get("is_global", 1)))
        added += 1
    return added
