"""
niche.py — нишевые эталоны, посчитанные ИЗ САМОЙ ВЫБОРКИ.

Философия (как в WB-проекте): пороги не с потолка, а от данных. "Много/мало"
определяется положением канала среди коллег, а не магической константой.

Поскольку каналы разного размера, сравнивать сырые просмотры нечестно —
нормируем на подписчиков (views-per-sub) и строим распределение по выборке.
Затем для каждого канала считаем:
  * niche_median_views  — ожидаемый уровень просмотров для его размера;
  * niche_level_ratio   — во сколько раз канал выше/ниже ожидания (1.0 = ровно).
"""

from __future__ import annotations

from dataclasses import dataclass

from .window import percentile


@dataclass
class NicheModel:
    """Эталон ниши, построенный по собранной выборке каналов."""
    median_vps: float          # медианный views-per-sub по нише
    p25_vps: float
    p75_vps: float
    n: int

    def expected_views(self, subs: int | None) -> float | None:
        """Ожидаемые просмотры на видео для канала данного размера."""
        if not subs or subs <= 0:
            return None
        return self.median_vps * subs

    def level_ratio(self, channel_median_views: float, subs: int | None) -> float | None:
        """
        Во сколько раз канал перформит выше/ниже ожидания по нише.
        >1 сильнее ниши, <1 слабее. None если размер неизвестен.
        """
        exp = self.expected_views(subs)
        if not exp or exp <= 0:
            return None
        return channel_median_views / exp


def build_niche_model(samples: list[tuple[float, int]]) -> NicheModel | None:
    """
    samples: список (channel_median_views, subscribers) по всем прошедшим gate каналам.
    Строит распределение views-per-sub. Нужно достаточно каналов для честности.
    """
    vps_values = []
    for median_views, subs in samples:
        if subs and subs > 0 and median_views > 0:
            vps_values.append(median_views / subs)
    if len(vps_values) < 5:
        return None  # мало данных — нишевую нормировку не строим
    vps_values.sort()
    return NicheModel(
        median_vps=percentile(vps_values, 50),
        p25_vps=percentile(vps_values, 25),
        p75_vps=percentile(vps_values, 75),
        n=len(vps_values),
    )
