"""
cache.py — SQLite-кэш ответов YouTube API.

Зачем: квота 10 000 единиц/день, а search.list стоит 100 за страницу. При
широком охвате повторные прогоны разорят квоту мгновенно. Кэш хранит сырые
ответы (каналы, видео, комменты) и переживает перезапуски — второй прогон по
тем же каналам не тратит ни единицы.

TTL по умолчанию — 7 дней: метрики каналов меняются медленно, свежести хватает.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

DEFAULT_TTL_SECONDS = 7 * 24 * 3600


class Cache:
    def __init__(self, path: str = "beatscout_cache.sqlite", ttl: int = DEFAULT_TTL_SECONDS):
        self.path = path
        self.ttl = ttl
        self._conn = sqlite3.connect(path)
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS cache (
                key       TEXT PRIMARY KEY,
                value     TEXT NOT NULL,
                fetched_at REAL NOT NULL
            )
        """)
        self._conn.commit()

    def get(self, key: str):
        """Возвращает распарсенное значение или None (если нет/протухло)."""
        row = self._conn.execute(
            "SELECT value, fetched_at FROM cache WHERE key = ?", (key,)
        ).fetchone()
        if not row:
            return None
        value, fetched_at = row
        if time.time() - fetched_at > self.ttl:
            return None
        return json.loads(value)

    def set(self, key: str, value) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO cache (key, value, fetched_at) VALUES (?, ?, ?)",
            (key, json.dumps(value, ensure_ascii=False), time.time()),
        )
        self._conn.commit()

    def stats(self) -> dict:
        n = self._conn.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
        return {"entries": n, "path": self.path}

    def close(self):
        self._conn.close()
