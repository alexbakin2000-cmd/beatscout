"""
queries.py — наборы поисковых запросов по нише битмейкинга.

Редактируется вручную: чтобы добавить артиста/жанр — просто допиши строку
в нужный список. Ничего перепрограммировать не нужно.

Ядро ниши — шаблон "[артист/настроение/жанр] type beat" + хвосты free /
free for profit / год. Битмейкеры сами называют так видео для SEO-находимости.
"""

QUERY_PRESETS = {
    # жанры/настроение — широкий охват
    "genres": [
        "dark type beat", "trap type beat", "drill type beat", "rage type beat",
        "hyperpop type beat", "jersey club type beat", "boom bap type beat",
        "lofi type beat", "rnb type beat", "afrobeat type beat", "phonk type beat",
        "sad type beat", "ambient type beat", "guitar type beat", "piano type beat",
        "free type beat", "free for profit type beat",
    ],
    # артисты-референсы (устаревают быстрее всего — дополняй свежими вручную)
    "artists": [
        "drake type beat", "travis scott type beat", "playboi carti type beat",
        "lil baby type beat", "21 savage type beat", "future type beat",
        "ken carson type beat", "destroy lonely type beat", "yeat type beat",
        "metro boomin type beat", "central cee type beat", "ice spice type beat",
        "juice wrld type beat", "the weeknd type beat", "sza type beat",
    ],
    # по году — ловит свежие, часто нестабильные каналы
    "recent": [
        "type beat 2025", "type beat 2026", "free type beat 2025",
        "free type beat 2026", "new type beat",
    ],
}


def build_query_list(presets: list[str], extra: list[str] | None = None) -> list[str]:
    """Собирает финальный список запросов из пресетов + ручных добавок, дедуп."""
    queries = []
    for p in presets:
        if p == "all":
            for v in QUERY_PRESETS.values():
                queries.extend(v)
        elif p in QUERY_PRESETS:
            queries.extend(QUERY_PRESETS[p])
    if extra:
        queries.extend(extra)
    if not queries:
        queries = QUERY_PRESETS["genres"]
    seen, out = set(), []
    for q in queries:
        if q.lower() not in seen:
            seen.add(q.lower())
            out.append(q)
    return out
