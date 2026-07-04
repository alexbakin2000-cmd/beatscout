"""
window.py — выбор рабочего окна анализа и расчёт baseline по нему.

Ключевая идея: история канала нестационарна. Канал, выросший с 1000 до
25000 просмотров, нельзя анализировать целиком — ранняя эпоха исказит
baseline и тренд. Поэтому:

  * рабочее окно   = последние ANALYSIS_WINDOW_MONTHS месяцев активности;
  * свежий срез    = последние FRESH_SLICE_WEEKS недель внутри окна;
  * baseline       = робастные перцентили просмотров ВНУТРИ окна (не за всю жизнь).

Поправка на возраст: видео моложе MIN_VIDEO_AGE_DAYS ещё не набрали охват,
поэтому в baseline и тренд они не идут — иначе любой свежак выглядит "тонущим".
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

# --- параметры окна (зафиксированы в методологии проекта) ---
ANALYSIS_WINDOW_MONTHS = 6      # за какой период меряем здоровье канала
FRESH_SLICE_WEEKS = 5           # "свежий срез" для сигнала горячести (~4–6 нед)
MIN_VIDEO_AGE_DAYS = 14         # моложе — ещё не созрело, в baseline не берём
DEATH_GATE_MONTHS = 9           # нет загрузок дольше → канал мёртв (gate, не здесь)


@dataclass
class Video:
    """Одно видео канала. views/likes/comments — публичные метрики."""
    published_at: datetime
    views: int
    likes: int | None = None
    comments: int | None = None
    title: str = ""
    description: str = ""

    def age_days(self, now: datetime) -> float:
        return (now - self.published_at).total_seconds() / 86400.0


@dataclass
class Window:
    """Результат выбора окна: видео, разбитые на зрелые/свежие, и метаданные."""
    all_in_window: list[Video]        # все видео внутри 6-мес окна
    mature: list[Video]               # зрелые (старше MIN_VIDEO_AGE_DAYS) — для baseline
    fresh: list[Video]                # свежий срез (последние ~5 недель)
    now: datetime
    window_start: datetime
    months: float


def select_window(videos: list[Video], now: datetime | None = None,
                  window_months: int = ANALYSIS_WINDOW_MONTHS) -> Window:
    """
    Отбирает видео последнего окна и разбивает на зрелые/свежие.
    Ранние эпохи (старше окна) отбрасываются по дате.
    """
    if now is None:
        now = datetime.now(timezone.utc)
    window_start = now - timedelta(days=window_months * 30)
    fresh_start = now - timedelta(weeks=FRESH_SLICE_WEEKS)

    in_window = [v for v in videos if v.published_at >= window_start]
    in_window.sort(key=lambda v: v.published_at)

    mature = [v for v in in_window if v.age_days(now) >= MIN_VIDEO_AGE_DAYS]
    fresh = [v for v in in_window if v.published_at >= fresh_start]

    return Window(
        all_in_window=in_window,
        mature=mature,
        fresh=fresh,
        now=now,
        window_start=window_start,
        months=window_months,
    )


# ---------- робастные перцентили (без numpy, чтобы ядро было лёгким) ----------

def percentile(sorted_vals: list[float], p: float) -> float:
    """
    Линейно интерполированный перцентиль. p в [0,100].
    sorted_vals должен быть отсортирован по возрастанию.
    """
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    rank = (p / 100.0) * (len(sorted_vals) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = rank - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac


@dataclass
class Baseline:
    """
    Форма распределения просмотров канала ВНУТРИ окна (по зрелым видео).
    Перцентили вместо среднего±σ: устойчивы к вирусным выбросам.
    """
    n: int
    p10: float        # "дно" — насколько проваливаются худшие видео
    p25: float
    median: float     # типичный уровень канала (baseline)
    p75: float
    p90: float        # "потолок" — на что канал способен (спящий резерв)
    iqr: float        # P75 - P25, робастный разброс
    dispersion: float # IQR / median — безразмерный разброс (замена CV)

    @property
    def ceiling_ratio(self) -> float:
        """P90 / median — во сколько раз лучшие видео обгоняют типичное."""
        return self.p90 / self.median if self.median > 0 else 0.0

    @property
    def floor_ratio(self) -> float:
        """P10 / median — насколько глубоко проваливается дно (0..1)."""
        return self.p10 / self.median if self.median > 0 else 0.0


def compute_baseline(videos: list[Video]) -> Baseline | None:
    """
    Считает baseline-перцентили по списку зрелых видео окна.
    Возвращает None, если данных мало (см. gate на ≥8–10 видео отдельно).
    """
    if len(videos) < 2:
        return None
    vals = sorted(float(v.views) for v in videos)
    median = percentile(vals, 50)
    p25 = percentile(vals, 25)
    p75 = percentile(vals, 75)
    iqr = p75 - p25
    return Baseline(
        n=len(vals),
        p10=percentile(vals, 10),
        p25=p25,
        median=median,
        p75=p75,
        p90=percentile(vals, 90),
        iqr=iqr,
        dispersion=(iqr / median) if median > 0 else 0.0,
    )
