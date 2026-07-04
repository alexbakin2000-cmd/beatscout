"""
scoring.py — агрегация сигналов в distress/fit и финальный приоритет.

Двухслойная модель:
  distress  — насколько каналу плохо (взвешенная сумма distress-сигналов);
  fit       — насколько это наш SEO-клиент (взвешенная сумма fit-сигналов);
  priority  — distress * fit, нормированный: горячий лид = плохо И чинимо.

Веса вынесены сюда (в реальном проекте — в config.yaml), потому что это
гипотезы, а не истина. Объяснение (explain) делает балл прозрачным, а не
чёрным ящиком — как прозрачные пороги в WB-проекте.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .window import Window, Baseline
from .distress import all_distress_signals
from .fit import all_fit_signals

# --- веса сигналов (сумма внутри слоя = 1.0) ---
# Философия: центр модели — ВИДИМОСТЬ, а не падение. Низкий уровень сам по себе
# (стабильно мало) — главный distress-сигнал; тренд/обвал — лишь один из входов.
DISTRESS_WEIGHTS = {
    "low_visibility": 0.40,
    "trend": 0.15,
    "sharp_drop": 0.13,
    "instability": 0.16,
    "fresh_flop": 0.11,
    "cadence_decay": 0.05,
}
# fit: доказанный потенциал (выстрел→затухание) ведущий, охват силён.
FIT_WEIGHTS = {
    "dormant_ceiling": 0.42,
    "reach_opportunity": 0.42,
    "recency": 0.10,
    "fixability": 0.06,
}


@dataclass
class ChannelScore:
    distress: float
    fit: float
    priority: float
    label: str
    distress_signals: dict[str, float]
    fit_signals: dict[str, float]
    explanation: str = ""


def _weighted(signals: dict[str, float], weights: dict[str, float]) -> float:
    return sum(signals[k] * w for k, w in weights.items() if k in signals)


def classify(distress: float, fit: float, baseline: Baseline,
             niche_level_ratio: float | None,
             distress_signals: dict[str, float] | None = None,
             fit_signals: dict[str, float] | None = None) -> str:
    """
    Ярлык состояния. Иерархия приоритета (из методологии):
      proven_potential       — был выстрел→затухание, потенциал доказан (высший);
      stable_underperforming — стабильно мало, низкая видимость (высокий);
      unstable               — болтанка на слабом уровне (средний);
      declining / dying       — теряет видимость прямо сейчас (тёплый лид);
      healthy                — сильный по нише, не наш.
    """
    ds = distress_signals or {}
    fs = fit_signals or {}

    strong_level = niche_level_ratio is not None and niche_level_ratio > 1.2
    if strong_level and distress < 30:
        return "healthy"

    # №1 доказанный потенциал: выстрел в прошлом + сейчас низкая видимость
    if fs.get("dormant_ceiling", 0) >= 45 and ds.get("low_visibility", 0) >= 40:
        return "proven_potential"

    # теряет видимость прямо сейчас — горячий по свежести
    if ds.get("sharp_drop", 0) >= 50 or (ds.get("trend", 0) >= 45 and ds.get("fresh_flop", 0) >= 45):
        return "declining"

    # болтанка на слабом уровне
    if ds.get("instability", 0) >= 60 and baseline.dispersion >= 0.8:
        return "unstable"

    # стабильно мало — цель, а не отброс
    if ds.get("low_visibility", 0) >= 45:
        return "stable_underperforming"

    if distress >= 35:
        return "declining"
    return "low_priority"


def build_explanation(label: str, ds: dict[str, float], fs: dict[str, float],
                      baseline: Baseline) -> str:
    """Короткое 'почему' человеческим языком."""
    parts = []
    if ds.get("low_visibility", 0) >= 45:
        parts.append("низкая видимость: просмотров мало относительно ниши — большой потенциал роста")
    if ds["trend"] >= 40:
        parts.append(f"просмотры ползут вниз (тренд {ds['trend']:.0f}/100)")
    if ds["sharp_drop"] >= 40:
        parts.append(f"свежий обвал −{ds['sharp_drop']:.0f}% к baseline")
    if ds["instability"] >= 40:
        parts.append(f"нестабильная видимость (IQR/медиана {baseline.dispersion:.2f})")
    if ds["fresh_flop"] >= 40:
        parts.append("новые релизы тонут ниже обычного")
    if ds["cadence_decay"] >= 40:
        parts.append("ритм загрузок замедляется")
    if fs.get("dormant_ceiling", 0) >= 45:
        parts.append(f"в прошлом выстреливал (потолок ×{baseline.ceiling_ratio:.1f}) — потенциал доказан")
    if fs.get("reach_opportunity", 0) >= 55:
        parts.append("охват ниже ожидаемого — есть куда расти через SEO")
    if fs["fixability"] >= 50:
        parts.append("слабая SEO-гигиена заголовков/описаний")
    reason = "; ".join(parts) if parts else "сигналы умеренные"
    return f"[{label}] {reason}"


def score_channel(window: Window, baseline: Baseline, subs: int | None,
                  niche_median_views: float | None = None,
                  niche_level_ratio: float | None = None) -> ChannelScore:
    """Полный скоринг одного канала на готовом окне и baseline."""
    ds = all_distress_signals(window, baseline, niche_level_ratio, subs, niche_median_views)
    fs = all_fit_signals(window, baseline, subs, niche_median_views)

    distress = _weighted(ds, DISTRESS_WEIGHTS)
    fit = _weighted(fs, FIT_WEIGHTS)
    # приоритет = геом. среднее (нужно И плохо/незаметно, И пригодно; ноль обнуляет)
    priority = (distress * fit) ** 0.5

    label = classify(distress, fit, baseline, niche_level_ratio, ds, fs)
    explanation = build_explanation(label, ds, fs, baseline)

    return ChannelScore(
        distress=round(distress, 1),
        fit=round(fit, 1),
        priority=round(priority, 1),
        label=label,
        distress_signals={k: round(v, 1) for k, v in ds.items()},
        fit_signals={k: round(v, 1) for k, v in fs.items()},
        explanation=explanation,
    )
