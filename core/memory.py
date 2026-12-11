import sqlite3
from pathlib import Path

from core.supabase_store import is_supabase_configured, sb_insert, sb_select, sb_update

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "users.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def init_memory_db():
    with sqlite3.connect(DB_PATH) as conn:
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
                "content": content[:1200],
                "outcome": outcome,
                "is_global": 1 if is_global else 0,
            },
        )
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "INSERT INTO atlas_memory (user_email, category, title, content, outcome, is_global) VALUES (?, ?, ?, ?, ?, ?)",
            (clean_email, category, title[:140], content[:1200], outcome, 1 if is_global else 0),
        )
        return int(cur.lastrowid)


def update_memory_outcome(memory_id: int, outcome: str):
    init_memory_db()
    if is_supabase_configured():
        sb_update("atlas_memory", {"outcome": outcome}, {"id": f"eq.{memory_id}"})
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("UPDATE atlas_memory SET outcome = ? WHERE id = ?", (outcome, memory_id))


def get_memories(user_email: str, limit: int = 50) -> list[dict]:
    if is_supabase_configured():
        rows_sb = sb_select(
            "atlas_memory",
            {
                "user_email": f"eq.{user_email.strip().lower()}",
                "order": "id.desc",
                "limit": str(limit),
            },
        )
        if rows_sb:
            return rows_sb
    init_memory_db()
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            """
            SELECT id, category, title, content, outcome, created_at, user_email
            FROM atlas_memory
            WHERE user_email = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (user_email.strip().lower(), limit),
        ).fetchall()
    return [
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


def get_global_memories(limit: int = 60) -> list[dict]:
    if is_supabase_configured():
        rows_sb = sb_select(
            "atlas_memory",
            {
                "is_global": "eq.1",
                "order": "id.desc",
                "limit": str(limit),
            },
        )
        if rows_sb:
            return rows_sb
    init_memory_db()
    with sqlite3.connect(DB_PATH) as conn:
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
    return [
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


def get_global_stats() -> tuple[int, int, int]:
    init_memory_db()
    with sqlite3.connect(DB_PATH) as conn:
        total = conn.execute("SELECT COUNT(*) FROM atlas_memory WHERE COALESCE(is_global, 1) = 1").fetchone()[0]
        users = conn.execute("SELECT COUNT(DISTINCT user_email) FROM atlas_memory WHERE COALESCE(is_global, 1) = 1").fetchone()[0]
        wins = conn.execute("SELECT COUNT(*) FROM atlas_memory WHERE COALESCE(is_global, 1) = 1 AND outcome = 'Acertó'").fetchone()[0]
    return int(total), int(users), int(wins)


def get_memory_context_text(user_email: str, max_items: int = 12) -> str:
    personal = get_memories(user_email, limit=max(4, max_items // 2)) if user_email else []
    global_items = get_global_memories(limit=max_items)
    seen_ids = set()
    combined = []
    for it in personal + global_items:
        if it["id"] not in seen_ids:
            seen_ids.add(it["id"])
            combined.append(it)
        if len(combined) >= max_items:
            break
    if not combined:
        return "Sin recuerdos previos todavía."
    lines = []
    for it in combined:
        scope = "Personal" if user_email and it.get("user_email") == user_email.strip().lower() else "Global"
        lines.append(f"- [{scope} | {it['category']}] {it['title']} ({it['outcome']}): {it['content'][:220]}")
    return "\n".join(lines)
