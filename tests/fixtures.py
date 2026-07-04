"""Хелперы для генерации синтетических каналов в тестах."""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from beatscout.window import Video

NOW = datetime(2026, 6, 30, tzinfo=timezone.utc)


def make_videos(specs, title="dark type beat free 140 bpm",
                description="Free for profit. Contact: prod@mail.com " * 3):
    """
    specs: список (days_ago, views, likes, comments).
    Возвращает list[Video] с одинаковыми тайтлом/описанием по умолчанию.
    """
    out = []
    for days_ago, views, likes, comments in specs:
        out.append(Video(
            published_at=NOW - timedelta(days=days_ago),
            views=views, likes=likes, comments=comments,
            title=title, description=description,
        ))
    return out


def steady_series(n, base_views, days_step=12, eng=0.04, jitter=0.0, start_days=170):
    """Ровный ряд: n видео примерно по base_views, опционально с шумом jitter."""
    specs = []
    rng = random.Random(42)
    for i in range(n):
        days_ago = start_days - i * days_step
        if days_ago < 1:
            days_ago = 1
        v = base_views
        if jitter:
            v = int(base_views * (1 + rng.uniform(-jitter, jitter)))
        v = max(1, v)
        specs.append((days_ago, v, int(v * eng * 0.8), int(v * eng * 0.2)))
    return make_videos(specs)
