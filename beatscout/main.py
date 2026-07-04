"""
main.py — пайплайн beatscout.

Поток (подчинён экономии квоты и визибилити-центричной модели):
  1. поиск по запросам → пул каналов;
  2. дешёвые метрики каналов (channels.list);
  3. ДЕШЁВЫЙ предфильтр: подписчики (>50k вон), быстрый gate;
  4. тяжёлый шаг только для выживших: видео каждого канала;
  5. окно + baseline + оставшиеся gate (мёртв / мало видео / ниша / накрутка);
  6. построение нишевого эталона ИЗ выборки (пороги от данных);
  7. скоринг каждого канала относительно ниши;
  8. сбор контактов из всех легальных источников;
  9. выгрузка в CSV, отсортированную по priority.

Запуск:
  export YT_API_KEY=...
  python -m beatscout.main --preset genres --max-pages 1 --out leads.csv
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import datetime, timezone

from .cache import Cache
from .contacts import extract_contacts
from .gates import (gate_subscribers, gate_dead, gate_niche,
                    gate_insufficient_data, gate_gross_bots)
from .niche import build_niche_model
from .queries import build_query_list
from .scoring import score_channel
from .window import select_window, compute_baseline
from .youtube_api import YouTubeClient, COST_SEARCH


def run(args) -> None:
    api_key = os.environ.get("YT_API_KEY")
    if not api_key:
        print("Задайте ключ: export YT_API_KEY=...", file=sys.stderr)
        sys.exit(1)

    now = datetime.now(timezone.utc)
    cache = Cache(args.cache)
    yt = YouTubeClient(api_key, cache)

    queries = build_query_list(args.preset.split(","),
                               args.queries.split(",") if args.queries else None)
    est = len(queries) * args.max_pages * COST_SEARCH
    print(f"[*] Запросов: {len(queries)} | оценка квоты на поиск ≈ {est} ед. (лимит 10000/день)")

    # 1. поиск
    channel_ids: set[str] = set()
    for q in queries:
        channel_ids |= yt.search_channels(q, args.max_pages)
    print(f"[*] Уникальных каналов: {len(channel_ids)}")

    # 2. дешёвые метрики
    channels = yt.get_channels(list(channel_ids))

    # 3. дешёвый предфильтр + 4. тяжёлый шаг для выживших
    analyzed = []  # (cid, info, videos, window, baseline)
    for cid, info in channels.items():
        if gate_subscribers(info["subs"]):          # >50k — дёшево отсекаем
            continue
        if not info["uploads_playlist"]:
            continue
        videos = yt.get_channel_videos(info["uploads_playlist"], args.videos_per_channel)
        if not videos:
            continue
        # gate, требующие видео
        if gate_dead(videos, now) or gate_niche(videos) or gate_gross_bots(videos):
            continue
        window = select_window(videos, now=now)
        if gate_insufficient_data(window):
            continue
        baseline = compute_baseline(window.mature)
        if baseline is None:
            continue
        analyzed.append((cid, info, videos, window, baseline))

    print(f"[*] Прошли gate и анализ: {len(analyzed)}")

    # 6. нишевый эталон из выборки
    samples = [(b.median, info["subs"]) for _, info, _, _, b in analyzed]
    niche = build_niche_model(samples)
    if niche:
        print(f"[*] Нишевый эталон построен по {niche.n} каналам "
              f"(медиана views/sub = {niche.median_vps:.4f})")
    else:
        print("[*] Нишевый эталон не построен (мало каналов) — скоринг по подписчикам")

    # 7-8. скоринг + контакты
    rows = []
    for cid, info, videos, window, baseline in analyzed:
        nm = niche.expected_views(info["subs"]) if niche else None
        nr = niche.level_ratio(baseline.median, info["subs"]) if niche else None
        s = score_channel(window, baseline, info["subs"], nm, nr)

        texts = [info["description"], info["branding_desc"]]
        texts += [v.description for v in videos]
        c = extract_contacts(texts)

        rows.append({
            "priority": s.priority,
            "label": s.label,
            "channel_title": info["title"],
            "channel_url": f"https://www.youtube.com/channel/{cid}",
            "subscribers": info["subs"] if info["subs"] is not None else "hidden",
            "median_views": int(baseline.median),
            "distress": s.distress,
            "fit": s.fit,
            "contactability": c.contactability,
            "emails": "; ".join(c.emails),
            **{f"link_{k}": v for k, v in c.platforms.items()},
            "explanation": s.explanation,
            **{f"d_{k}": v for k, v in s.distress_signals.items()},
            **{f"f_{k}": v for k, v in s.fit_signals.items()},
        })

    # опциональные фильтры
    if args.require_contact:
        rows = [r for r in rows if r["contactability"] != "none"]
    if args.min_priority:
        rows = [r for r in rows if r["priority"] >= args.min_priority]

    rows.sort(key=lambda r: r["priority"], reverse=True)

    # 9. выгрузка
    all_keys = []
    for r in rows:
        for k in r:
            if k not in all_keys:
                all_keys.append(k)
    with open(args.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=all_keys)
        w.writeheader()
        w.writerows(rows)

    print(f"\n[✓] Записано {len(rows)} каналов в {args.out}")
    print(f"[*] Квота потрачена: ~{yt.quota_used} ед. | кэш: {cache.stats()['entries']} записей")
    if rows:
        top = rows[:5]
        print("\nТоп-5 по приоритету:")
        for r in top:
            print(f"  {r['priority']:5}  [{r['label']:22}] {r['channel_title'][:34]:34} "
                  f"{r['contactability']}")


def main():
    ap = argparse.ArgumentParser(description="beatscout — поиск нестабильных битмейкерских каналов под SEO")
    ap.add_argument("--preset", default="genres", help="genres, artists, recent, all (через запятую)")
    ap.add_argument("--queries", default=None, help="свои запросы через запятую (добавятся к пресету)")
    ap.add_argument("--max-pages", type=int, default=1, help="страниц поиска на запрос (1 стр = 50 видео, 100 ед.)")
    ap.add_argument("--videos-per-channel", type=int, default=40)
    ap.add_argument("--require-contact", action="store_true", help="только каналы с контактами")
    ap.add_argument("--min-priority", type=float, default=0, help="порог приоритета для попадания в CSV")
    ap.add_argument("--cache", default="beatscout_cache.sqlite")
    ap.add_argument("--out", default="leads.csv")
    run(ap.parse_args())


if __name__ == "__main__":
    main()
