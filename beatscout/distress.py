"""
distress.py — сигналы "насколько каналу плохо" (каждый 0..100).

Все сигналы считаются ВНУТРИ рабочего окна по зрелым видео (см. window.py).
Итог агрегируется в scoring.py — здесь только отдельные призмы.

Сигналы:
  trend        — направление: регрессия просмотров во времени (нормированная);
  sharp_drop   — резкость свежего обвала против baseline;
  instability  — разброс (IQR/median), ВЗВЕШЕННЫЙ слабостью уровня;
  fresh_flop   — проседают ли последние релизы относительно baseline-медианы;
  cadence      — растут ли промежутки между загрузками (затухание ритма).

Важно (из методологии): сам по себе разброс — НЕ сигнал. "Скачет, но всё равно
много" = здоровый шумный канал. Разброс засчитывается только при низком/падающем
уровне. Это зашито в instability через level_weakness.
"""

from __future__ import annotations

from datetime import datetime

from .window import Video, Window, Baseline


def _clip(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


def _linreg_slope(xs: list[float], ys: list[float]) -> float:
    """МНК-наклон y по x. Возвращает 0 при вырожденных данных."""
    n = len(xs)
    if n < 2:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = sum((x - mx) ** 2 for x in xs)
    return num / den if den else 0.0


def signal_trend(mature: list[Video], baseline: Baseline, now: datetime) -> float:
    """
    Тренд просмотров в окне. Падение вниз → высокий distress.
    Наклон нормируется на baseline-медиану → "% от типичного уровня в месяц",
    чтобы каналы разного размера сравнивались честно.
    """
    if len(mature) < 3 or baseline.median <= 0:
        return 0.0
    # x в днях от первого видела окна, y — просмотры
    t0 = min(v.published_at for v in mature)
    xs = [(v.published_at - t0).total_seconds() / 86400.0 for v in mature]
    ys = [float(v.views) for v in mature]
    slope_per_day = _linreg_slope(xs, ys)
    # перевод в долю медианы за 30 дней
    monthly_frac = (slope_per_day * 30.0) / baseline.median
    # только падение интересно; -100% в мес и круче = максимум
    if monthly_frac >= 0:
        return 0.0
    return _clip(-monthly_frac * 100.0)


def signal_sharp_drop(window: Window, baseline: Baseline) -> float:
    """
    Резкость свежего обвала: медиана свежего среза против baseline-медианы окна.
    Свежий срез уже отфильтрован по дате; здесь поправка на возраст не нужна,
    но совсем молодые (< пары дней) лучше бы не доминировали — берём медиану среза.
    """
    if not window.fresh or baseline.median <= 0:
        return 0.0
    fresh_vals = sorted(float(v.views) for v in window.fresh)
    fresh_median = fresh_vals[len(fresh_vals) // 2]
    drop = (baseline.median - fresh_median) / baseline.median
    if drop <= 0:
        return 0.0
    return _clip(drop * 100.0)


def signal_instability(baseline: Baseline, niche_level_ratio: float | None = None) -> float:
    """
    Нестабильность = разброс, ВЗВЕШЕННЫЙ слабостью уровня.

    dispersion = IQR / median (робастная замена CV).
    level_weakness в [0..1]: 1 = канал слабый по своей нише, 0 = сильный.
    Итог = dispersion * level_weakness — высокий разброс на СИЛЬНОМ уровне гасится.

    niche_level_ratio — позиция канала по нише (1.0 = медиана ниши, >1 сильнее).
    Если ниши ещё нет (одиночный канал), level_weakness берём нейтральным 0.5.
    """
    dispersion = baseline.dispersion  # 0..~2+
    if niche_level_ratio is None:
        level_weakness = 0.5
    else:
        # ratio 0.3 (втрое слабее ниши) → weakness ~1; ratio 2 (вдвое сильнее) → ~0
        level_weakness = _clip(1.0 - (niche_level_ratio - 0.5) / 1.5, 0.0, 1.0)
    raw = dispersion * level_weakness
    # dispersion ~0.8 уже заметная болтанка; масштабируем к 0..100
    return _clip(raw * 80.0)


def signal_fresh_flop(window: Window, baseline: Baseline) -> float:
    """
    Проваливаются ли последние релизы ниже P25 канала.
    Отличается от sharp_drop тем, что смотрит на КАЖДОЕ свежее видео,
    а не на медиану среза — ловит "новьё выходит и тонет".
    """
    if not window.fresh or baseline.median <= 0:
        return 0.0
    below = sum(1 for v in window.fresh if v.views < baseline.p25)
    frac_below = below / len(window.fresh)
    # глубина провала относительно медианы
    fresh_vals = [float(v.views) for v in window.fresh]
    avg_fresh = sum(fresh_vals) / len(fresh_vals)
    depth = max(0.0, (baseline.median - avg_fresh) / baseline.median)
    return _clip((frac_below * 0.5 + depth * 0.5) * 100.0)


def signal_cadence_decay(mature: list[Video], now: datetime) -> float:
    """
    Затухание ритма: растут ли промежутки между загрузками.
    Сравниваем средний интервал в первой половине окна со второй.
    """
    if len(mature) < 4:
        return 0.0
    vids = sorted(mature, key=lambda v: v.published_at)
    gaps = [(vids[i + 1].published_at - vids[i].published_at).days
            for i in range(len(vids) - 1)]
    if len(gaps) < 2:
        return 0.0
    mid = len(gaps) // 2
    early = gaps[:mid]
    late = gaps[mid:]
    early_avg = sum(early) / len(early) if early else 0
    late_avg = sum(late) / len(late) if late else 0
    if early_avg <= 0:
        return 0.0
    growth = (late_avg - early_avg) / early_avg
    if growth <= 0:
        return 0.0
    return _clip(growth * 60.0)  # удвоение интервала ≈ 60 баллов


def signal_low_visibility(baseline: Baseline, subs: int | None,
                          niche_median_views: float | None) -> float:
    """
    Низкая видимость сама по себе — самостоятельный сигнал, БЕЗ требования падения.
    Это профиль "стабильно мало": ровный поток видео, но просмотры низкие.
    Такой канал — цель, а не отброс: SEO поднимает всю линейку.
    """
    if niche_median_views and niche_median_views > 0:
        ratio = baseline.median / niche_median_views
        return _clip((1.0 - ratio) * 100.0)
    if subs and subs > 0:
        vps = baseline.median / subs
        return _clip((0.1 - vps) / 0.1 * 100.0)
    return 0.0  # без эталона не штрафуем


def all_distress_signals(window: Window, baseline: Baseline,
                         niche_level_ratio: float | None = None,
                         subs: int | None = None,
                         niche_median_views: float | None = None) -> dict[str, float]:
    """Считает все distress-сигналы. Возвращает dict имя→балл (0..100)."""
    return {
        "low_visibility": signal_low_visibility(baseline, subs, niche_median_views),
        "trend": signal_trend(window.mature, baseline, window.now),
        "sharp_drop": signal_sharp_drop(window, baseline),
        "instability": signal_instability(baseline, niche_level_ratio),
        "fresh_flop": signal_fresh_flop(window, baseline),
        "cadence_decay": signal_cadence_decay(window.mature, window.now),
    }
