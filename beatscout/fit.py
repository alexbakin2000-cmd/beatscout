"""
fit.py — сигналы "насколько это МОЙ клиент под SEO" (каждый 0..100).

Distress говорит "каналу плохо". Fit отвечает на другой вопрос: "плохо ли ему
по причине, которую можно починить оптимизацией, и оценит ли автор предложение?".
Канал может умирать безнадёжно (контент не цепляет, автор ушёл) — это не наш клиент.

Сигналы:
  quality_vs_reach  — высокий engagement + низкий охват = хороший контент,
                      проблема в дистрибуции = идеальный SEO-клиент;
  fixability        — доля "управляемой" проблемы: плохие тайтлы, нет ключей,
                      пустые описания (чинится SEO) vs автор просто молчит;
  recency           — насколько недавно начался спад (свежий лид = тёплый);
  dormant_ceiling   — был ли выброс вверх в прошлом (доказательство потенциала).
"""

from __future__ import annotations

import re
from datetime import datetime

from .window import Video, Window, Baseline
from .gates import NICHE_MARKERS


def _clip(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


def median_engagement(videos: list[Video]) -> float | None:
    """Медианный engagement (лайки+комменты)/просмотры по видео с данными."""
    rates = []
    for v in videos:
        if v.likes is not None and v.views >= 50:
            rates.append((v.likes + (v.comments or 0)) / v.views)
    if len(rates) < 3:
        return None
    rates.sort()
    return rates[len(rates) // 2]


def signal_reach_opportunity(window: Window, baseline: Baseline,
                             subs: int | None,
                             niche_median_views: float | None) -> float:
    """
    Потенциал прироста от SEO = насколько низкая у канала видимость.
    Чем ниже просмотры относительно ниши (или подписчиков) — тем больше
    места для роста через оптимизацию, тем лучше клиент.

    ВАЖНО (из методологии): engagement здесь НЕ участвует. SEO вытягивает
    видимость даже у видео с 500 просмотров и 2 лайками — низкие реакции не
    дисквалифицируют. Единственный жёсткий критерий годности (достаточно видео,
    живой канал) уже проверен в gate. Engagement остаётся только грубым
    анти-накрутка gate, но не мерой "качества клиента".
    """
    if niche_median_views and niche_median_views > 0:
        ratio = baseline.median / niche_median_views
        # ratio 0.2 (впятеро ниже ниши) → ~100; ratio 1 (вровень) → 0
        return _clip((1.0 - ratio) * 100.0)
    if subs and subs > 0:
        # запасной прокси: просмотры на видео против подписчиков
        vps = baseline.median / subs
        return _clip((0.1 - vps) / 0.1 * 100.0)  # <10% от subs = дефицит охвата
    return 50.0  # нет данных для сравнения — нейтрально


def signal_fixability(window: Window) -> float:
    """
    Доля управляемой (SEO-чинимой) проблемы по метаданным свежих+зрелых видео.
    Плохие тайтлы (без ключей, слишком короткие), пустые описания → высокий балл:
    есть что оптимизировать. Если метаданные уже хорошие — SEO мало поможет.
    """
    vids = window.mature or window.all_in_window
    if not vids:
        return 0.0
    problems = 0
    checks = 0
    for v in vids:
        title = v.title or ""
        desc = v.description or ""
        # 1. нет нишевых ключей в тайтле
        checks += 1
        if not NICHE_MARKERS.search(title):
            problems += 1
        # 2. слишком короткий тайтл (< 20 симв — недооптимизирован)
        checks += 1
        if len(title.strip()) < 20:
            problems += 1
        # 3. пустое/куцее описание
        checks += 1
        if len(desc.strip()) < 40:
            problems += 1
    return _clip(problems / checks * 100.0) if checks else 0.0


def signal_recency(window: Window, baseline: Baseline) -> float:
    """
    Насколько НЕДАВНО начался спад. Свежий обвал = автор ещё активен и переживает
    = тёплый лид. Прокси: доля падения сосредоточена в свежем срезе.
    """
    if not window.fresh or baseline.median <= 0:
        return 0.0
    # если свежие видео заметно ниже медианы — спад идёт прямо сейчас
    fresh_vals = [float(v.views) for v in window.fresh]
    avg_fresh = sum(fresh_vals) / len(fresh_vals)
    recent_drop = max(0.0, (baseline.median - avg_fresh) / baseline.median)
    # и канал ещё заливает (есть свежие видео вообще) — уже плюс
    activity_bonus = 30.0 if len(window.fresh) >= 1 else 0.0
    return _clip(recent_drop * 70.0 + activity_bonus)


def signal_dormant_ceiling(baseline: Baseline) -> float:
    """
    Спящий потолок: P90 сильно выше медианы → канал УМЕЕТ выстреливать,
    просто не реализует потенциал сейчас. Доказательство, что SEO даст результат.
    """
    ratio = baseline.ceiling_ratio  # P90/median
    if ratio <= 1.5:
        return 0.0  # ровный канал, без скрытого резерва
    # ratio 2 → ~40, ratio 4+ → 100
    return _clip((ratio - 1.5) / 2.5 * 100.0)


def all_fit_signals(window: Window, baseline: Baseline, subs: int | None,
                    niche_median_views: float | None = None) -> dict[str, float]:
    """Считает все fit-сигналы. Возвращает dict имя→балл (0..100)."""
    return {
        "reach_opportunity": signal_reach_opportunity(window, baseline, subs, niche_median_views),
        "fixability": signal_fixability(window),
        "recency": signal_recency(window, baseline),
        "dormant_ceiling": signal_dormant_ceiling(baseline),
    }
