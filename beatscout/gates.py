"""
gates.py — бинарный отсев каналов ДО дорогого анализа.

Философия воронки: широко сверху, жёстко на фильтрах. SEO-скрипт масштабируется
почти на любое видео, поэтому цель — пропустить максимум валидных каналов, а не
отобрать "лучших". Gate отсекает только то, что заведомо бесполезно:

  * мёртвые (нет загрузок > 9 мес — автору писать некому);
  * вне сегмента (> 50k подписчиков);
  * без статистики (< MIN_VIDEOS_IN_WINDOW видео в окне — перцентили недостоверны);
  * грубая накрутка (просмотры есть, реакций ноль);
  * не ниша (нет признаков битмейкинга в заголовках).

Каждый gate возвращает причину отказа (строку) или None если канал прошёл.
Это не баллы — чисто пропускной контроль.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from .window import Video, Window, DEATH_GATE_MONTHS

MAX_SUBSCRIBERS = 50_000
MIN_VIDEOS_IN_WINDOW = 8          # меньше — нельзя честно считать перцентили/тренд
GROSS_BOT_VIEW_FLOOR = 2000       # при таких просмотрах реакции обязаны быть
GROSS_BOT_ENGAGEMENT = 0.001      # < 0.1% (лайки+комм)/просмотры при больших просмотрах

# маркеры ниши в заголовках видео
NICHE_MARKERS = re.compile(
    r"type beat|free beat|beat\b|prod\.|instrumental|"
    r"\d{2,3}\s?bpm|free for profit",
    re.IGNORECASE,
)


def gate_dead(videos: list[Video], now: datetime, months: int = DEATH_GATE_MONTHS) -> str | None:
    """Нет загрузок дольше N месяцев → канал мёртв."""
    if not videos:
        return "no_videos"
    last = max(v.published_at for v in videos)
    if (now - last) > timedelta(days=months * 30):
        return f"dead_no_uploads_{months}mo"
    return None


def gate_subscribers(subs: int | None) -> str | None:
    """Выше потолка → вне целевого сегмента. Скрытые счётчики пропускаем."""
    if subs is not None and subs > MAX_SUBSCRIBERS:
        return "too_many_subscribers"
    return None


def gate_insufficient_data(window: Window, min_videos: int = MIN_VIDEOS_IN_WINDOW) -> str | None:
    """Мало зрелых видео в окне → статистика недостоверна."""
    if len(window.mature) < min_videos:
        return f"insufficient_data_{len(window.mature)}_videos"
    return None


def gate_gross_bots(videos: list[Video]) -> str | None:
    """
    Грубая накрутка: на видео с большими просмотрами почти нет реакций.
    Это НЕ точный детектор (умную накрутку не ловит) — только явный мусор.
    """
    flagged = 0
    checked = 0
    for v in videos:
        if v.likes is None:
            continue
        if v.views >= GROSS_BOT_VIEW_FLOOR:
            checked += 1
            eng = (v.likes + (v.comments or 0)) / v.views
            if eng < GROSS_BOT_ENGAGEMENT:
                flagged += 1
    # если бОльшая часть проверяемых видео — мёртвые по реакциям
    if checked >= 3 and flagged / checked > 0.6:
        return "gross_bot_views"
    return None


def gate_niche(videos: list[Video], min_hits: int = 2) -> str | None:
    """Нет признаков битмейкинга в заголовках → не наша ниша."""
    hits = sum(1 for v in videos if NICHE_MARKERS.search(v.title or ""))
    if hits < min_hits:
        return "not_beatmaking_niche"
    return None


def run_gates(videos: list[Video], window: Window, subs: int | None,
              now: datetime | None = None) -> list[str]:
    """
    Прогоняет все gate. Возвращает список причин отказа (пустой = канал прошёл).
    Дешёвые проверки (subs, niche) в реальном пайплайне делаются раньше дорогих,
    но здесь собраны вместе для тестируемости ядра.
    """
    if now is None:
        now = datetime.now(timezone.utc)
    reasons = []
    for check in (
        gate_subscribers(subs),
        gate_dead(videos, now),
        gate_niche(videos),
        gate_insufficient_data(window),
        gate_gross_bots(window.all_in_window),
    ):
        if check:
            reasons.append(check)
    return reasons
