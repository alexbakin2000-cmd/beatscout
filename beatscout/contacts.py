"""
contacts.py — сбор публичных контактов владельца канала из всех легальных источников.

Источники (всё, что автор САМ опубликовал для связи):
  * описания всех видео канала;
  * описание и ссылки канала (about / brandingSettings);
  * закреплённые/топовые комментарии автора (часто "buy beats here").

Что НЕ делаем (граница приватности и ToS):
  * не обходим капчу на email во вкладке "О канале";
  * не скрейпим в обход API;
  * не ищем данные, которые автор не публиковал для связи (никакого деанона).

Логика: автор разместил контакт для связи по битам → собираем. Не разместил → не лезем.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")

# площадки, где битмейкеры принимают предложения / продают биты
PLATFORM_PATTERNS = {
    "beatstars":  re.compile(r"(?:https?://)?(?:www\.)?beatstars\.com/[A-Za-z0-9_./\-]+", re.I),
    "instagram":  re.compile(r"(?:https?://)?(?:www\.)?(?:instagram\.com|instagr\.am)/[A-Za-z0-9_.]+", re.I),
    "telegram":   re.compile(r"(?:https?://)?(?:t\.me|telegram\.me)/[A-Za-z0-9_]+", re.I),
    "discord":    re.compile(r"(?:https?://)?discord\.(?:gg|com)/[A-Za-z0-9/]+", re.I),
    "soundcloud": re.compile(r"(?:https?://)?(?:www\.)?soundcloud\.com/[A-Za-z0-9_\-]+", re.I),
    "spotify":    re.compile(r"(?:https?://)?open\.spotify\.com/artist/[A-Za-z0-9]+", re.I),
    "twitter":    re.compile(r"(?:https?://)?(?:www\.)?(?:twitter\.com|x\.com)/[A-Za-z0-9_]+", re.I),
    "linktree":   re.compile(r"(?:https?://)?(?:www\.)?linktr\.ee/[A-Za-z0-9_]+", re.I),
    "website":    re.compile(r"(?:https?://)?(?:www\.)?[A-Za-z0-9\-]+\.(?:com|net|store|shop|beat|link)/?[A-Za-z0-9_./\-]*", re.I),
}

# домены, которые не считаем "контактом продавца" (шум)
NOISE_DOMAINS = ("youtube.com", "youtu.be", "google.com")


@dataclass
class Contacts:
    emails: list[str] = field(default_factory=list)
    platforms: dict[str, str] = field(default_factory=dict)  # platform -> первая ссылка

    @property
    def has_email(self) -> bool:
        return bool(self.emails)

    @property
    def has_any(self) -> bool:
        return bool(self.emails or self.platforms)

    @property
    def contactability(self) -> str:
        """Насколько легко связаться — для приоритизации."""
        if self.emails:
            return "email"          # прямой email — лучший канал
        if self.platforms:
            return "social_only"    # только соцсети — хуже, но ок
        return "none"


def _clean_platform_url(url: str) -> str:
    if not url.startswith("http"):
        url = "https://" + url
    return url.rstrip(".,);]")


def extract_contacts(texts: list[str]) -> Contacts:
    """
    Парсит контакты из списка текстов (описания видео, about, комменты).
    Дедуплицирует, приоритезирует email.
    """
    blob = "\n".join(t for t in texts if t)
    c = Contacts()

    # email
    seen_emails = set()
    for m in EMAIL_RE.findall(blob):
        low = m.lower()
        # отсечь мусорные (example, no-reply и т.п.)
        if low in seen_emails or "example." in low or low.startswith("no-reply"):
            continue
        seen_emails.add(low)
        c.emails.append(m)

    # платформы
    for name, pat in PLATFORM_PATTERNS.items():
        for hit in pat.findall(blob):
            url = _clean_platform_url(hit)
            low = url.lower()
            if any(nd in low for nd in NOISE_DOMAINS):
                continue
            if name == "website":
                # не считать доменами из email-адресов и известными почтовиками
                if any(low.endswith(e.split("@")[-1].lower()) or e.split("@")[-1].lower() in low
                       for e in c.emails):
                    continue
                if any(mail in low for mail in ("gmail.", "yahoo.", "hotmail.",
                                                "outlook.", "mail.ru", "icloud.",
                                                "proton.", "yandex.")):
                    continue
                if any(p in low for p in ("beatstars", "instagram", "soundcloud",
                                          "spotify", "twitter", "linktr", "discord", "t.me")):
                    continue
            if name not in c.platforms:
                c.platforms[name] = url
            break

    return c
