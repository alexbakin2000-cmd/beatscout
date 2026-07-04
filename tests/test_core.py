"""
Тесты ядра под визибилити-центричную модель.
Три профиля-мишени: доказанный потенциал, стабильно-мало, болтанка.
Плюс контроль gate и что сильный по нише канал отсекается.
"""

from __future__ import annotations

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from beatscout.window import select_window, compute_baseline
from beatscout.gates import run_gates
from beatscout.scoring import score_channel
from tests.fixtures import NOW, make_videos, steady_series


def _full_score(videos, subs=5000, niche_median=None, niche_ratio=None):
    w = select_window(videos, now=NOW)
    b = compute_baseline(w.mature)
    assert b is not None, "baseline не посчитался — мало зрелых видео"
    return score_channel(w, b, subs, niche_median, niche_ratio), w, b


def test_gate_dead_channel():
    vids = make_videos([(380 + i * 12, 1000, 40, 8) for i in range(10)])
    w = select_window(vids, now=NOW)
    assert any("dead" in r for r in run_gates(vids, w, subs=5000, now=NOW))


def test_gate_too_many_subs():
    vids = steady_series(12, 3000)
    w = select_window(vids, now=NOW)
    assert "too_many_subscribers" in run_gates(vids, w, subs=80_000, now=NOW)


def test_gate_insufficient_data():
    vids = steady_series(4, 3000)
    w = select_window(vids, now=NOW)
    assert any("insufficient_data" in r for r in run_gates(vids, w, subs=5000, now=NOW))


def test_growth_not_flagged():
    early = [(170 - i * 10, 1000, 40, 8) for i in range(6)]
    recent = [(80 - i * 10, 25000, 1000, 200) for i in range(8)]
    vids = make_videos(early + recent)
    score, w, b = _full_score(vids, niche_median=25000, niche_ratio=1.5)
    assert b.median > 10000, f"baseline перекошен ранней эпохой: {b.median}"
    assert score.label == "healthy", f"вырос и силён → healthy, а не {score.label}"


def test_proven_potential_top_priority():
    spikes = [(165, 9000, 360, 90), (150, 7500, 300, 70), (138, 8200, 320, 80)]
    decay = [(120 - i * 12, 400, 18, 4) for i in range(9)]
    vids = make_videos(spikes + decay)
    score, w, b = _full_score(vids, niche_median=4000, niche_ratio=0.4)
    assert b.ceiling_ratio > 1.5, f"потолок не виден: {b.ceiling_ratio}"
    assert score.fit_signals["dormant_ceiling"] >= 45, score.fit_signals
    assert score.label == "proven_potential", score.label


def test_stable_low_is_target_not_reject():
    vids = steady_series(12, 350, eng=0.05, jitter=0.1)
    score, w, b = _full_score(vids, niche_median=4000, niche_ratio=0.25)
    assert score.distress_signals["low_visibility"] >= 45, score.distress_signals
    assert score.label == "stable_underperforming", score.label
    assert score.fit > 30, f"стабильно-мало валиден: fit={score.fit}"


def test_low_engagement_does_not_disqualify():
    specs = [(160 - i * 12, 500, 2, 0) for i in range(12)]
    vids = make_videos(specs)
    score, w, b = _full_score(vids, niche_median=4000, niche_ratio=0.2)
    assert score.fit_signals["reach_opportunity"] >= 55, score.fit_signals
    assert score.label in ("stable_underperforming", "proven_potential"), score.label


def test_noisy_low_is_unstable():
    vals = [80, 900, 120, 800, 90, 950, 110, 850, 100, 780, 95, 820]
    specs = [(160 - i * 12, v, int(v * 0.05), int(v * 0.02)) for i, v in enumerate(vals)]
    vids = make_videos(specs)
    score, w, b = _full_score(vids, niche_median=3000, niche_ratio=0.3)
    assert score.distress_signals["instability"] >= 60, score.distress_signals
    assert score.label in ("unstable", "proven_potential"), score.label


def test_noisy_but_high_is_healthy():
    vals = [20000, 45000, 22000, 40000, 25000, 43000, 21000, 38000,
            24000, 41000, 23000, 39000]
    specs = [(160 - i * 12, v, int(v * 0.04), int(v * 0.01)) for i, v in enumerate(vals)]
    vids = make_videos(specs)
    score, w, b = _full_score(vids, niche_median=20000, niche_ratio=1.6)
    assert score.label == "healthy", f"сильный по нише → healthy, а не {score.label}"


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
