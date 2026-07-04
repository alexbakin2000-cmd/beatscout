"""
youtube_api.py — обёртка над YouTube Data API v3 с кэшированием.

Порядок работы подчинён экономии квоты (search.list = 100 ед.!):
  1. search.list по запросам → channelId (дорого, кэшируем);
  2. channels.list пачками по 50 → дёшевые метрики + about (1 ед. на пачку);
  3. дешёвый предфильтр (подписчики, ниша) ДО тяжёлого шага;
  4. playlistItems + videos.list только для выживших → видео с метриками;
  5. (опц.) commentThreads для закреплённых контактов.

Каждый ответ кэшируется в SQLite — повторный прогон почти не тратит квоту.
"""

from __future__ import annotations

from datetime import datetime, timezone

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from .cache import Cache
from .window import Video

# стоимость в единицах квоты (для оценки)
COST_SEARCH = 100
COST_LIST = 1


class YouTubeClient:
    def __init__(self, api_key: str, cache: Cache | None = None):
        self.yt = build("youtube", "v3", developerKey=api_key, cache_discovery=False)
        self.cache = cache or Cache()
        self.quota_used = 0

    # ---------- поиск ----------
    def search_channels(self, query: str, max_pages: int = 1) -> set[str]:
        """search.list → множество channelId. Кэшируется по (query, max_pages)."""
        ck = f"search::{query}::{max_pages}"
        cached = self.cache.get(ck)
        if cached is not None:
            return set(cached)

        channel_ids = set()
        page_token = None
        for _ in range(max_pages):
            try:
                resp = self.yt.search().list(
                    q=query, type="video", part="snippet",
                    maxResults=50, pageToken=page_token, order="relevance",
                ).execute()
            except HttpError as e:
                print(f"[!] search '{query}': {e}")
                break
            self.quota_used += COST_SEARCH
            for item in resp.get("items", []):
                channel_ids.add(item["snippet"]["channelId"])
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        self.cache.set(ck, list(channel_ids))
        return channel_ids

    # ---------- дешёвые метрики каналов ----------
    def get_channels(self, channel_ids: list[str]) -> dict[str, dict]:
        """channels.list пачками по 50. Возвращает cid -> info."""
        info = {}
        uncached = []
        for cid in channel_ids:
            c = self.cache.get(f"channel::{cid}")
            if c is not None:
                info[cid] = c
            else:
                uncached.append(cid)

        for i in range(0, len(uncached), 50):
            batch = uncached[i:i + 50]
            try:
                resp = self.yt.channels().list(
                    part="snippet,statistics,contentDetails,brandingSettings",
                    id=",".join(batch), maxResults=50,
                ).execute()
            except HttpError as e:
                print(f"[!] channels.list: {e}")
                continue
            self.quota_used += COST_LIST
            for ch in resp.get("items", []):
                stats = ch.get("statistics", {})
                branding = ch.get("brandingSettings", {})
                rec = {
                    "channel_id": ch["id"],
                    "title": ch["snippet"]["title"],
                    "description": ch["snippet"].get("description", ""),
                    "branding_desc": branding.get("channel", {}).get("description", ""),
                    "country": ch["snippet"].get("country", ""),
                    "subs": (int(stats["subscriberCount"])
                             if not stats.get("hiddenSubscriberCount") and "subscriberCount" in stats
                             else None),
                    "video_count": int(stats.get("videoCount", 0)),
                    "uploads_playlist": ch["contentDetails"]["relatedPlaylists"].get("uploads"),
                }
                info[ch["id"]] = rec
                self.cache.set(f"channel::{ch['id']}", rec)
        return info

    # ---------- тяжёлый шаг: видео канала ----------
    def get_channel_videos(self, uploads_playlist: str, max_videos: int = 40) -> list[Video]:
        """playlistItems → videoIds → videos.list. Кэшируется по плейлисту."""
        ck = f"videos::{uploads_playlist}::{max_videos}"
        cached = self.cache.get(ck)
        if cached is not None:
            return [self._dict_to_video(d) for d in cached]

        # 1. собрать videoIds
        video_ids = []
        page_token = None
        while len(video_ids) < max_videos:
            try:
                resp = self.yt.playlistItems().list(
                    part="contentDetails", playlistId=uploads_playlist,
                    maxResults=min(50, max_videos - len(video_ids)), pageToken=page_token,
                ).execute()
            except HttpError:
                break
            self.quota_used += COST_LIST
            for it in resp.get("items", []):
                video_ids.append(it["contentDetails"]["videoId"])
            page_token = resp.get("nextPageToken")
            if not page_token:
                break

        # 2. метрики видео
        videos = []
        raw = []
        for i in range(0, len(video_ids), 50):
            batch = video_ids[i:i + 50]
            try:
                resp = self.yt.videos().list(
                    part="snippet,statistics", id=",".join(batch), maxResults=50,
                ).execute()
            except HttpError:
                continue
            self.quota_used += COST_LIST
            for v in resp.get("items", []):
                st = v.get("statistics", {})
                d = {
                    "published_at": v["snippet"]["publishedAt"],
                    "views": int(st.get("viewCount", 0)),
                    "likes": int(st["likeCount"]) if "likeCount" in st else None,
                    "comments": int(st["commentCount"]) if "commentCount" in st else None,
                    "title": v["snippet"].get("title", ""),
                    "description": v["snippet"].get("description", ""),
                }
                raw.append(d)
                videos.append(self._dict_to_video(d))
        self.cache.set(ck, raw)
        return videos

    @staticmethod
    def _dict_to_video(d: dict) -> Video:
        return Video(
            published_at=datetime.fromisoformat(d["published_at"].replace("Z", "+00:00")),
            views=d["views"], likes=d.get("likes"), comments=d.get("comments"),
            title=d.get("title", ""), description=d.get("description", ""),
        )
