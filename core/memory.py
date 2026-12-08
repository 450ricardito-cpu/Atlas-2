import sqlite3
from pathlib import Path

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
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )


def add_memory(user_email: str, category: str, title: str, content: str, outcome: str = "pendiente") -> int:
    init_memory_db()
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "INSERT INTO atlas_memory (user_email, category, title, content, outcome) VALUES (?, ?, ?, ?, ?)",
            (user_email.strip().lower(), category, title, content, outcome),
        )
        return int(cur.lastrowid)


def update_memory_outcome(memory_id: int, outcome: str):
    init_memory_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("UPDATE atlas_memory SET outcome = ? WHERE id = ?", (outcome, memory_id))


def get_memories(user_email: str, limit: int = 50) -> list[dict]:
    init_memory_db()
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            """
            SELECT id, category, title, content, outcome, created_at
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
        }
        for r in rows
    ]


def get_memory_context_text(user_email: str, max_items: int = 12) -> str:
    items = get_memories(user_email, limit=max_items)
    if not items:
        return "Sin recuerdos previos todavía."
    lines = []
    for it in items:
        lines.append(f"- [{it['category']}] {it['title']} ({it['outcome']}): {it['content'][:220]}")
    return "\n".join(lines)
