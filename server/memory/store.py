"""Persistent memory: explicitly saved facts, preferences and projects.

A tiny SQLite table, deliberately separate from the in-RAM conversation history.
Only relevant rows are retrieved per turn (simple keyword overlap, no embeddings
and no vector database), and credentials/sensitive content are refused.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

CATEGORIES = {"preference", "project", "fact", "routine", "reminder"}

_STOPWORDS = {
    "the", "and", "for", "you", "your", "that", "this", "with", "from", "have",
    "has", "are", "was", "were", "what", "when", "where", "who", "how", "why",
    "can", "could", "would", "should", "please", "about", "into", "then", "than",
    "there", "here", "they", "them", "his", "her", "its", "our", "out", "not",
    "but", "get", "got", "did", "does", "doing", "will", "just", "know", "like",
    "want", "need", "make", "made", "one", "two", "all", "any", "use", "using",
    *"""mình bạn tôi anh chị em là và thì mà của có không gì nào này đó kia đây vậy thế sao được cho với để khi nếu như cũng đã đang sẽ rồi nữa
    nhé nha à ạ ơi đi vào lên lại những các một hay hoặc muốn cần biết làm nhớ""".split(),
}

# Content that must never be persisted even if the user asks us to remember it.
_SENSITIVE_RE = re.compile(
    r"\b(password|passwd|pwd|api[ _-]?key|secret|token|credential|passphrase|"
    r"ssn|social security|credit card|card number|cvv|iban|routing number|"
    r"mật khẩu|mã pin|mã otp|số thẻ|số tài khoản|căn cước|cccd|cmnd)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Memory:
    id: int
    content: str
    category: str
    created_at: float
    updated_at: float
    last_accessed_at: float | None

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "content": self.content,
            "category": self.category,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_accessed_at": self.last_accessed_at,
        }


def looks_sensitive(content: str) -> bool:
    return bool(_SENSITIVE_RE.search(content or ""))


class MemoryStore:
    """SQLite-backed memory. All access is parameterized and lock-guarded."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.create_function("lower", 1, str.lower, deterministic=True)  # SQLite's own leaves "Đ" and "É" as they are
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'fact',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    last_accessed_at REAL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category)"
            )
            self._conn.commit()

    def add(self, content: str, category: str = "fact") -> Memory | None:
        """Save a memory. Returns None when the content is refused as sensitive."""
        content = (content or "").strip()
        if not content:
            raise ValueError("memory content must not be empty")
        if looks_sensitive(content):
            log.warning("refused to store a memory that looks sensitive")
            return None
        category = category if category in CATEGORIES else "fact"
        now = time.time()
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM memories WHERE lower(content) = lower(?) LIMIT 1",
                (content,),
            ).fetchone()
            if row is not None:
                self._conn.execute(
                    "UPDATE memories SET updated_at = ?, category = ? WHERE id = ?",
                    (now, category, row["id"]),
                )
                self._conn.commit()
                target_id = row["id"]
            else:
                cur = self._conn.execute(
                    "INSERT INTO memories (content, category, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (content, category, now, now),
                )
                self._conn.commit()
                target_id = cur.lastrowid
        return self.get(target_id)

    def get(self, memory_id: int) -> Memory | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM memories WHERE id = ?", (memory_id,)
            ).fetchone()
        return self._row(row)

    def list(self, limit: int = 200) -> list[Memory]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM memories ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._row(r) for r in rows]

    def update(
        self, memory_id: int, content: str | None = None, category: str | None = None
    ) -> Memory | None:
        existing = self.get(memory_id)
        if existing is None:
            return None
        new_content = existing.content if content is None else content.strip()
        if not new_content:
            raise ValueError("memory content must not be empty")
        if content is not None and looks_sensitive(new_content):
            log.warning("refused to update a memory that looks sensitive")
            return None
        new_category = category if category in CATEGORIES else existing.category
        with self._lock:
            self._conn.execute(
                "UPDATE memories SET content = ?, category = ?, updated_at = ? WHERE id = ?",
                (new_content, new_category, time.time(), memory_id),
            )
            self._conn.commit()
        return self.get(memory_id)

    def delete(self, memory_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0])

    def search(self, query: str, limit: int = 5) -> list[Memory]:
        """Return memories whose content overlaps the query's meaningful words."""
        tokens = _tokens(query)
        if not tokens or limit <= 0:
            return []
        clauses = " OR ".join("lower(content) LIKE ?" for _ in tokens)
        params = [f"%{t}%" for t in tokens]
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM memories WHERE {clauses} ORDER BY updated_at DESC LIMIT 100",
                params,
            ).fetchall()
            scored = []
            for row in rows:
                text = row["content"].lower()
                score = sum(1 for t in tokens if t in text)
                scored.append((score, row["updated_at"], row))
            scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
            top = [r for _, _, r in scored[:limit]]
            if top:
                now = time.time()
                self._conn.executemany(
                    "UPDATE memories SET last_accessed_at = ? WHERE id = ?",
                    [(now, r["id"]) for r in top],
                )
                self._conn.commit()
        return [self._row(r) for r in top]

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def _row(row) -> Memory | None:
        if row is None:
            return None
        return Memory(
            id=row["id"],
            content=row["content"],
            category=row["category"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_accessed_at=row["last_accessed_at"],
        )


def _tokens(text: str, limit: int = 8) -> list[str]:
    words = re.findall(r"[\w']{3,}|\w*[^\W\x00-\x7f]\w*", (text or "").lower())  # Vietnamese says much with two letters: "mẹ", "cá"
    seen: list[str] = []
    for word in words:
        if word in _STOPWORDS or word in seen:
            continue
        seen.append(word)
        if len(seen) >= limit:
            break
    return seen
